# publisher.py
import json
import time
import yaml
import argparse
import paho.mqtt.client as mqtt_client
import traci

# TOPIC = "ETA-LLM/sumo"
with open("../config.yaml", "r") as f:
    config = yaml.safe_load(f)

def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cfg", required=True, help="path to .sumocfg")
    ap.add_argument("--step-length", default="1", help="SUMO step length (s)")
    ap.add_argument("--host", default="127.0.0.1", help="MQTT broker host")
    ap.add_argument("--port", type=int, default=1883, help="MQTT broker port")
    ap.add_argument("--topic", default="ETA-LLM/sumo", help="MQTT topic to publish frames")
    ap.add_argument("--qos", type=int, default=1, choices=[0,1,2], help="MQTT QoS")
    return ap.parse_args()

    
def connect_mqtt(host: str, port: int, client_id : str) -> mqtt_client.Client:
    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            print(f"[MQTT] Connected to {host}:{port}")
        else:
            print(f"[MQTT] Failed to connect, rc={rc}")
    
    def on_disconnect(client, userdata,  flags, rc, properties=None):
        print(f"[MQTT] Disconnected rc={rc}")
        
    client = mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2, client_id=client_id)
    client.on_connect = on_connect
    # client.user_data_set(latency)
    client.connect(host, port, keepalive=60)
    client.on_disconnect = on_disconnect
    client.loop_start()
    return client

def build_frame(sim_time: float) -> dict:
    vehicles = []
    for vid in traci.vehicle.getIDList():
        try:
            edge   = traci.vehicle.getRoadID(vid)
            lane   = traci.vehicle.getLaneID(vid)
            pos    = traci.vehicle.getLanePosition(vid)
            speed  = traci.vehicle.getSpeed(vid)
            x, y   = traci.vehicle.getPosition(vid)
            angle  = traci.vehicle.getAngle(vid)
            route  = list(traci.vehicle.getRoute(vid))
            type_id = traci.vehicle.getTypeID(vid)
            vehicles.append({
                "veh_id": vid,
                "edge_id": edge,
                "lane_id": lane,
                "lane_pos": pos,
                "x": x, "y": y, "angle": angle,
                "speed": speed,
                "route_edges": route,
                "type_id": type_id
            })
        except traci.TraCIException:
            pass

    # --- events (per step) ---
    events = {
        "departed_ids": list(traci.simulation.getDepartedIDList()),
        "arrived_ids":  list(traci.simulation.getArrivedIDList()),
        "teleported_ids": list(traci.simulation.getStartingTeleportIDList())
    }

    # --- traffic lights snapshot (optional) ---
    tls = []
    for tls_id in traci.trafficlight.getIDList():
        try:
            tls.append({
                "tls_id": tls_id,
                "state": traci.trafficlight.getRedYellowGreenState(tls_id),
                "phase_index": traci.trafficlight.getPhase(tls_id),
                "remaining": traci.trafficlight.getNextSwitch(tls_id) - sim_time
            })
        except traci.TraCIException:
            pass

    return {
        "sim_time": int(sim_time),
        "vehicles": vehicles,
        "events": events,
        "tls": tls
    }

def on_publish(client, userdata, mid, reason_code=None, properties=None):
    t1 = time.monotonic()
    t0 = userdata.pop(mid, None)
    if t0 is not None:
        rtt_ms = (t1 - t0) * 1000
        print(f"[QoS1 RTT] mid={mid}  {rtt_ms:.2f} ms")
    else:
        print(f"on_publish but t0 not found for mid={mid}")

def main():
    latency = {}
    client = connect_mqtt(config["MQTT_BROKER"]["IP"], config["MQTT_BROKER"]["port"], client_id="test_publisher", latency=latency)
    client.on_publish = on_publish
    test = 0
    while True:
        payload = json.dumps({"test" : test}, separators=(",", ":"))
        t0 = time.monotonic()
        info = client.publish("ETA-LLM/sumo", payload=payload, qos=1)
        latency[info.mid] = t0
        test += 1
        time.sleep(2)
        

if __name__ == "__main__":
    main()