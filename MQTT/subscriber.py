import json
import queue
import sys
import time
import yaml
import argparse
import paho.mqtt.client as mqtt_client
import traci

# TOPIC = "ETA-LLM/sumo"
with open("../config.yaml", "r") as f:
    config = yaml.safe_load(f)

# 主執行緒專用：存收到、待套用的 frame
# frame_q = queue.Queue(maxsize=100)
car_set = set()
last_time = -1  # 丟掉過時 frame
topic_table = {}

def connect_mqtt(host: str, port: int, TOPIC: str, client_id: str) -> mqtt_client:
    def on_connect(client, userdata, flags, rc, properties=None):
        if rc == 0:
            client.subscribe(topic=TOPIC, qos=1)
            print("Connected to MQTT Broker!")
        else:
            print("Failed to connect, return code %d\n", rc)
            
    client = mqtt_client.Client(mqtt_client.CallbackAPIVersion.VERSION2, client_id=client_id)
    # client.on_connect = on_connect
    # client.username_pw_set(123, 456)
    client.connect(host, port)
    return client

##############
# Subscriber #
##############
# def subscribe(client: mqtt_client.Client, frame_q: queue.Queue):
#     def on_message(client, userdata, msg):
#         # 在 network thread：只做輕量處理，丟到 Queue
#         try:
#             frame = json.loads(msg.payload.decode())
#             sim_time = int(frame.get("sim_time", -1))
#             # 丟掉顯著過舊的資料（選擇性）
#             if sim_time >= 0:
#                 try:
#                     frame_q.put_nowait(frame)
#                 except queue.Full:
#                     # 佇列滿了就丟掉最舊的一個，避免阻塞
#                     try:
#                         frame_q.get_nowait()
#                         frame_q.put_nowait(frame)
#                     except queue.Empty:
#                         pass
#         except Exception as e:
#             print("Bad message:", e)

#     client.on_message = on_message

def subscribe(client: mqtt_client.Client, q: queue.Queue, topic: str):
    client.subscribe(topic, qos=1)

    def on_topic_message(client, userdata, msg):
        try:
            body = json.loads(msg.payload.decode('utf-8'))
            q.put_nowait(body)
        except Exception as e:
            print("Bad message:", e, msg.payload[:200])

    client.message_callback_add(topic, on_topic_message)

    # 可選：給沒被 match 的主題一個保底 logger，而不是覆蓋別人的 handler
    if not getattr(client, "_has_default_on_message", False):
        def on_message_default(client, userdata, msg):
            print("unhandled topic:", msg.topic)
        client.on_message = on_message_default
        client._has_default_on_message = True
    
def apply_frame_to_sumo(frame):
    global last_time
    sim_time = int(frame["sim_time"])
    # 丟掉過時 frame
    if sim_time < last_time:
        return
    last_time = sim_time

    # 推進到該時間
    while traci.simulation.getTime() < sim_time:
        traci.simulationStep()

    # existing_ids = set(traci.vehicle.getIDList())
    
    # 事件：移除到達 
    for vid in frame.get("events", {}).get("arrived_ids", []):
        if vid in car_set:
            try:
                traci.vehicle.remove(vid)
            except traci.TraCIException:
                pass
            car_set.discard(vid)

    # 事件：新增/路徑
    for v in frame.get("vehicles", []):
        vid = v["veh_id"]
        if vid not in car_set:
            rid = f"r_{vid}"
            route_edges = v.get("route_edges") or []
            try:
                if route_edges:
                    if rid not in traci.route.getIDList():
                        traci.route.add(rid, route_edges)
                else:
                    edge_id = v.get("edge_id")
                    if rid not in traci.route.getIDList() and edge_id:
                        traci.route.add(rid, [edge_id])
                traci.vehicle.add(vid, routeID=rid, typeID=v["type_id"])
                traci.vehicle.setSpeedMode(vid, 0)  # 允許硬同步
                car_set.add(vid)
            except traci.TraCIException:
                # 可能因為時序尚未到、邊不存在等
                pass

    # 同步位置速度
    for v in frame.get("vehicles", []):
        vid = v["veh_id"]
        if vid in car_set:
            x, y = v.get("x"), v.get("y")
            angle = v.get("angle", 0.0)
            edge = v.get("edge_id")
            lane = v.get("lane_id")
            lanePos = v.get("lane_pos", 0.0)
            speed = v.get("speed", 0.0)
            try:
                if x is not None and y is not None and edge is not None:
                    # lane 索引用 0 或依需要解析 lane_id 最後的 _N
                    traci.vehicle.moveToXY(vid, edgeID=edge, lane=0, x=x, y=y, angle=angle, keepRoute=2)
                elif lane is not None:
                    traci.vehicle.moveTo(vid, lane, lanePos)
                traci.vehicle.setSpeed(vid, speed)
            except traci.TraCIException:
                pass

    # 同步號誌（可選）
    for t in frame.get("tls", []):
        try:
            tls_id = t["tls_id"]
            traci.trafficlight.setRedYellowGreenState(tls_id, t["state"])
            traci.trafficlight.setPhase(tls_id, t["phase_index"])
            traci.trafficlight.setPhaseDuration(tls_id, t["remaining"])
        except traci.TraCIException:
            pass
    
def main():
    client = connect_mqtt(config["MQTT_BROKER"]["IP"], config["MQTT_BROKER"]["port"], "ETA-LLM/sumo", "XXX")
    frame_q = queue.Queue(maxsize=100)
    subscribe(client, frame_q, "ETA-LLM/sumo")
    client.loop_start()
    try:
        while True:
            try:
                frame = frame_q.get(timeout=1.0)
                print(frame)
            except:
                continue
    finally:
        client.loop_stop()
        client.disconnect()
    
if __name__ == "__main__":
    # run_sumo()
    main()