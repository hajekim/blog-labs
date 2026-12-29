package com.hajekim.flinkops;

import org.apache.flink.api.common.eventtime.WatermarkStrategy;
import org.apache.flink.api.common.functions.OpenContext;
import org.apache.flink.api.common.state.StateTtlConfig;
import org.apache.flink.api.common.state.ValueState;
import org.apache.flink.api.common.state.ValueStateDescriptor;
import org.apache.flink.api.common.typeinfo.TypeInformation;
import org.apache.flink.configuration.CheckpointingOptions;
import org.apache.flink.configuration.Configuration;
import org.apache.flink.configuration.StateBackendOptions;
import org.apache.flink.contrib.streaming.state.EmbeddedRocksDBStateBackend;
import org.apache.flink.metrics.Counter;
import org.apache.flink.streaming.api.CheckpointingMode;
import org.apache.flink.streaming.api.datastream.DataStream;
import org.apache.flink.streaming.api.datastream.SingleOutputStreamOperator;
import org.apache.flink.streaming.api.environment.StreamExecutionEnvironment;
import org.apache.flink.streaming.api.functions.KeyedProcessFunction;
import org.apache.flink.streaming.api.functions.sink.RichSinkFunction;
import org.apache.flink.streaming.api.functions.source.RichParallelSourceFunction;
import org.apache.flink.streaming.api.functions.windowing.ProcessWindowFunction;
import org.apache.flink.streaming.api.windowing.assigners.TumblingEventTimeWindows;
import org.apache.flink.streaming.api.windowing.windows.TimeWindow;
import org.apache.flink.util.Collector;
import org.apache.flink.util.OutputTag;

import java.io.Serializable;
import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.Random;
import java.util.UUID;

public class FlinkOpsPlaybookJob {

    public static final OutputTag<OrderEvent> LATE_DLQ_TAG =
            new OutputTag<OrderEvent>("late-events-dlq", TypeInformation.of(OrderEvent.class)) {};

    public static class OrderEvent implements Serializable {
        private static final long serialVersionUID = 1L;
        public String key;
        public int partitionId;
        public long eventTimeMs;
        public byte[] payload;

        public OrderEvent() {}

        public OrderEvent(String key, int partitionId, long eventTimeMs, byte[] payload) {
            this.key = key;
            this.partitionId = partitionId;
            this.eventTimeMs = eventTimeMs;
            this.payload = payload;
        }
    }

    public static void main(String[] args) throws Exception {
        Map<String, String> params = parseArgs(args);
        String scenario = params.getOrDefault("scenario", "idle");
        boolean fix = Boolean.parseBoolean(params.getOrDefault("fix", "false"));
        String checkpointDir = params.getOrDefault("checkpoint-dir", "");
        int parallelism = Integer.parseInt(params.getOrDefault("parallelism", "4"));

        Configuration conf = new Configuration();
        if ("backpressure".equals(scenario) && fix) {
            conf.setString("taskmanager.network.memory.buffer-debloat.enabled", "true");
            conf.setString("taskmanager.network.memory.buffer-debloat.target", "500ms");
        }
        if ("state-ttl".equals(scenario)) {
            conf.set(StateBackendOptions.STATE_BACKEND, "rocksdb");
            conf.setBoolean(CheckpointingOptions.INCREMENTAL_CHECKPOINTS, true);
        }

        StreamExecutionEnvironment env = StreamExecutionEnvironment.getExecutionEnvironment(conf);
        env.setParallelism(parallelism);

        if (!checkpointDir.isEmpty()) {
            env.getCheckpointConfig().setCheckpointStorage(checkpointDir);
        }

        switch (scenario) {
            case "idle":
                runIdleWatermarkScenario(env, fix);
                break;
            case "backpressure":
                runBackpressureCheckpointScenario(env, fix);
                break;
            case "state-ttl":
                runRocksDbStateTtlScenario(env, fix);
                break;
            default:
                throw new IllegalArgumentException("Unknown scenario: " + scenario);
        }

        env.execute("flink-ops-playbook-" + scenario + "-fix-" + fix);
    }

    private static void runIdleWatermarkScenario(StreamExecutionEnvironment env, boolean fix) {
        env.enableCheckpointing(10_000L, CheckpointingMode.EXACTLY_ONCE);

        WatermarkStrategy<OrderEvent> strategy = WatermarkStrategy
                .<OrderEvent>forBoundedOutOfOrderness(Duration.ofSeconds(2))
                .withTimestampAssigner((event, ts) -> event.eventTimeMs);

        if (fix) {
            strategy = strategy.withIdleness(Duration.ofSeconds(5));
        }

        DataStream<OrderEvent> stream = env
                .addSource(new IdlePartitionSource())
                .name("simulated-4-partition-kafka")
                .assignTimestampsAndWatermarks(strategy)
                .name("watermark-assigner");

        SingleOutputStreamOperator<String> windowed = stream
                .keyBy(e -> e.partitionId)
                .window(TumblingEventTimeWindows.of(Duration.ofSeconds(5)))
                .allowedLateness(Duration.ofSeconds(fix ? 2 : 0))
                .sideOutputLateData(LATE_DLQ_TAG)
                .process(new WindowCountProcessFunction())
                .name("tumbling-5s-window");

        windowed.addSink(new MetricLoggingSink("window_emitted")).name("window-sink");

        windowed.getSideOutput(LATE_DLQ_TAG)
                .map(e -> "LATE_DLQ|p=" + e.partitionId + "|ts=" + e.eventTimeMs)
                .addSink(new MetricLoggingSink("late_dlq"))
                .name("late-dlq-sink");
    }

    private static void runBackpressureCheckpointScenario(StreamExecutionEnvironment env, boolean fix) {
        env.enableCheckpointing(2_000L, CheckpointingMode.EXACTLY_ONCE);
        env.getCheckpointConfig().setCheckpointTimeout(4_000L);
        env.getCheckpointConfig().setMinPauseBetweenCheckpoints(500L);
        env.getCheckpointConfig().setMaxConcurrentCheckpoints(1);
        env.getCheckpointConfig().setTolerableCheckpointFailureNumber(100);

        if (fix) {
            env.getCheckpointConfig().enableUnalignedCheckpoints(true);
            env.getCheckpointConfig().setAlignedCheckpointTimeout(Duration.ofMillis(0));
        }

        env.addSource(new HighThroughputSource(2048))
                .name("high-throughput-source")
                .rebalance()
                .addSink(new SlowBackpressureSink(15L))
                .name("slow-downstream-sink");
    }

    private static void runRocksDbStateTtlScenario(StreamExecutionEnvironment env, boolean fix) {
        env.setStateBackend(new EmbeddedRocksDBStateBackend(true));
        env.enableCheckpointing(5_000L, CheckpointingMode.EXACTLY_ONCE);
        env.getCheckpointConfig().setMinPauseBetweenCheckpoints(1_000L);
        env.getCheckpointConfig().setTolerableCheckpointFailureNumber(10);

        env.addSource(new HighCardinalityUuidSource(1024, 1500))
                .name("high-cardinality-uuid-source")
                .keyBy(e -> e.key)
                .process(new StatefulSessionFunction(fix))
                .name("rocksdb-state-operator")
                .addSink(new MetricLoggingSink("state_processed"))
                .name("state-sink");
    }

    /**
     * Simulates 4 Kafka partitions:
     * Partitions 0, 1, 2 emit steadily at 200 events/s.
     * Partition 3 emits for 6s, goes idle for 18s (triggering watermark stall),
     * then emits 150 delayed events (timestamp = now - 16s) to test late-data DLQ behavior.
     */
    public static class IdlePartitionSource extends RichParallelSourceFunction<OrderEvent> {
        private volatile boolean running = true;

        @Override
        public void run(SourceContext<OrderEvent> ctx) throws Exception {
            int subtask = getRuntimeContext().getTaskInfo().getIndexOfThisSubtask();
            long startMs = System.currentTimeMillis();
            boolean lateBurstSent = false;
            byte[] empty = new byte[0];

            while (running) {
                long now = System.currentTimeMillis();
                long elapsed = now - startMs;

                if (subtask == 3) {
                    if (elapsed < 5_000L) {
                        ctx.collect(new OrderEvent("k-" + subtask, subtask, now, empty));
                        Thread.sleep(5);
                    } else if (elapsed < 18_000L) {
                        Thread.sleep(100);
                    } else if (!lateBurstSent) {
                        long lateTs = now - 16_000L;
                        for (int i = 0; i < 150 && running; i++) {
                            ctx.collect(new OrderEvent("late-" + i, subtask, lateTs + i, empty));
                        }
                        lateBurstSent = true;
                        Thread.sleep(50);
                    } else {
                        ctx.collect(new OrderEvent("k-" + subtask, subtask, now, empty));
                        Thread.sleep(5);
                    }
                } else {
                    ctx.collect(new OrderEvent("k-" + subtask, subtask, now, empty));
                    Thread.sleep(5);
                }
            }
        }

        @Override
        public void cancel() {
            running = false;
        }
    }

    public static class WindowCountProcessFunction
            extends ProcessWindowFunction<OrderEvent, String, Integer, TimeWindow> {
        private transient Counter windowCounter;

        @Override
        public void open(OpenContext openContext) {
            this.windowCounter = getRuntimeContext().getMetricGroup().counter("window_emitted_count");
        }

        @Override
        public void process(Integer key, Context ctx, Iterable<OrderEvent> elements, Collector<String> out) {
            long cnt = 0;
            for (OrderEvent ignored : elements) {
                cnt++;
            }
            windowCounter.inc();
            out.collect("WINDOW|p=" + key + "|end=" + ctx.window().getEnd() + "|cnt=" + cnt);
        }
    }

    public static class HighThroughputSource extends RichParallelSourceFunction<OrderEvent> {
        private final int payloadBytes;
        private volatile boolean running = true;

        public HighThroughputSource(int payloadBytes) {
            this.payloadBytes = payloadBytes;
        }

        @Override
        public void run(SourceContext<OrderEvent> ctx) {
            int subtask = getRuntimeContext().getTaskInfo().getIndexOfThisSubtask();
            Random rnd = new Random(42L + subtask);
            byte[] buf = new byte[payloadBytes];
            rnd.nextBytes(buf);
            long seq = 0;
            while (running) {
                ctx.collect(new OrderEvent("bp-" + (seq++), subtask, System.currentTimeMillis(), buf));
            }
        }

        @Override
        public void cancel() {
            running = false;
        }
    }

    public static class SlowBackpressureSink extends RichSinkFunction<OrderEvent> {
        private final long sleepMs;
        private transient Counter processed;

        public SlowBackpressureSink(long sleepMs) {
            this.sleepMs = sleepMs;
        }

        @Override
        public void open(OpenContext openContext) {
            this.processed = getRuntimeContext().getMetricGroup().counter("sink_processed_count");
        }

        @Override
        public void invoke(OrderEvent value, Context context) throws Exception {
            Thread.sleep(sleepMs);
            processed.inc();
        }
    }

    public static class HighCardinalityUuidSource extends RichParallelSourceFunction<OrderEvent> {
        private final int payloadBytes;
        private final int eventsPerSecPerSubtask;
        private volatile boolean running = true;

        public HighCardinalityUuidSource(int payloadBytes, int eventsPerSecPerSubtask) {
            this.payloadBytes = payloadBytes;
            this.eventsPerSecPerSubtask = eventsPerSecPerSubtask;
        }

        @Override
        public void run(SourceContext<OrderEvent> ctx) throws Exception {
            int subtask = getRuntimeContext().getTaskInfo().getIndexOfThisSubtask();
            Random rnd = new Random(100L + subtask);
            int batchSize = Math.max(1, eventsPerSecPerSubtask / 20);
            while (running) {
                long batchStart = System.currentTimeMillis();
                for (int i = 0; i < batchSize && running; i++) {
                    byte[] payload = new byte[payloadBytes];
                    rnd.nextBytes(payload);
                    ctx.collect(new OrderEvent(UUID.randomUUID().toString(), subtask, batchStart, payload));
                }
                long spent = System.currentTimeMillis() - batchStart;
                if (spent < 50L) {
                    Thread.sleep(50L - spent);
                }
            }
        }

        @Override
        public void cancel() {
            running = false;
        }
    }

    public static class StatefulSessionFunction extends KeyedProcessFunction<String, OrderEvent, String> {
        private final boolean enableTtl;
        private transient ValueState<byte[]> sessionState;
        private transient Counter updates;

        public StatefulSessionFunction(boolean enableTtl) {
            this.enableTtl = enableTtl;
        }

        @Override
        public void open(OpenContext openContext) {
            ValueStateDescriptor<byte[]> desc = new ValueStateDescriptor<>("session_payload", byte[].class);
            if (enableTtl) {
                StateTtlConfig ttlConfig = StateTtlConfig.newBuilder(Duration.ofSeconds(10))
                        .setUpdateType(StateTtlConfig.UpdateType.OnCreateAndWrite)
                        .setStateVisibility(StateTtlConfig.StateVisibility.NeverReturnExpired)
                        .cleanupInRocksdbCompactFilter(1000L)
                        .build();
                desc.enableTimeToLive(ttlConfig);
            }
            this.sessionState = getRuntimeContext().getState(desc);
            this.updates = getRuntimeContext().getMetricGroup().counter("state_updates_count");
        }

        @Override
        public void processElement(OrderEvent value, Context ctx, Collector<String> out) throws Exception {
            sessionState.update(value.payload);
            updates.inc();
        }
    }

    public static class MetricLoggingSink extends RichSinkFunction<String> {
        private final String metricName;
        private transient Counter counter;

        public MetricLoggingSink(String metricName) {
            this.metricName = metricName;
        }

        @Override
        public void open(OpenContext openContext) {
            this.counter = getRuntimeContext().getMetricGroup().counter(metricName + "_count");
        }

        @Override
        public void invoke(String value, Context context) {
            counter.inc();
        }
    }

    private static Map<String, String> parseArgs(String[] args) {
        Map<String, String> map = new HashMap<>();
        for (String arg : args) {
            if (arg.startsWith("--") && arg.contains("=")) {
                int idx = arg.indexOf('=');
                map.put(arg.substring(2, idx), arg.substring(idx + 1));
            }
        }
        return map;
    }
}
