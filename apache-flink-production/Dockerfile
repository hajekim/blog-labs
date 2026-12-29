FROM flink:1.20.4-java17

# Enable official GCS filesystem plugin (Workload Identity / ADC)
RUN mkdir -p /opt/flink/plugins/gs-fs-hadoop \
 && cp /opt/flink/opt/flink-gs-fs-hadoop-1.20.4.jar /opt/flink/plugins/gs-fs-hadoop/

# Copy compiled job JAR into Flink Kubernetes Operator usrlib path
RUN mkdir -p /opt/flink/usrlib
COPY target/flink-ops-playbook.jar /opt/flink/usrlib/flink-ops-playbook.jar
