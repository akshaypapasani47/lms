set -e
mkdir -p /tmp/hadoop-wordcount/input
printf '%s\n' 'big data spark' 'spark hadoop' 'big data' > /tmp/hadoop-wordcount/input/data.txt
hadoop jar /opt/hadoop/share/hadoop/mapreduce/hadoop-mapreduce-examples-3.4.3.jar wordcount /tmp/hadoop-wordcount/input /tmp/hadoop-wordcount/output
echo "----- WORD COUNT OUTPUT -----"
cat /tmp/hadoop-wordcount/output/part-r-00000