#!/bin/bash

SIMULATE_TIME=$1
INSERTION_RATE=$2
MAP_NAME=$3

TOTAL=20
echo -ne "[                                                  ] 0% (0/$TOTAL)\r"
for i in $(seq 1 $TOTAL); do
    # echo "=== Run $i/20 for map: ${MAP_NAME} ==="
    cd ${MAP_NAME}
    python ../tools/randomTrips.py -n map.net.xml -o osm.rou.xml --route-file routes.rou.xml -b 0 -e ${SIMULATE_TIME} --fringe-factor 100 --insertion-rate ${INSERTION_RATE} --validate --trip-attributes "type=\"car\""
    cd ..
    python convert_trips_type.py --input ${MAP_NAME}/osm.rou.xml --output ${MAP_NAME}/test.rou.xml
    python generate_dataset_cpa.py --map ${MAP_NAME} --sim_time ${SIMULATE_TIME} --insertion_rate ${INSERTION_RATE}
    
    sleep 1
    PERCENT=$(( i * 100 / TOTAL ))
    FILLED=$(( i * 50 / TOTAL ))
    EMPTY=$(( 50 - FILLED ))
    BAR=$(printf "%${FILLED}s" | tr ' ' '#')
    BAR="$BAR$(printf "%${EMPTY}s")"
    echo -ne "[$BAR] $PERCENT% ($i/$TOTAL)\r"
done
echo "[Success] Dataset generated for map: ${MAP_NAME} with insertion rate: ${INSERTION_RATE} and simulation time: ${SIMULATE_TIME}"