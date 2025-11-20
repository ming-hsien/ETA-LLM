import random
import json
import queue
import time
import traci
import argparse
import yaml

from collections import deque
import copy
import random
import threading

import MQTT.subscriber as mqttSUB
import MQTT.publisher as mqttPUB

import pickle as pk

random.seed(42)

with open("../config.yaml", "r") as f:
    config = yaml.safe_load(f)

# -----------------------------
# Delay simulation config
# -----------------------------
DELAY_ENABLED = True
HISTORY_MAX_STEPS = 600
history = deque(maxlen=HISTORY_MAX_STEPS)
delay_table = {}
RNG = random.Random(42)
DELAY_PARAMS = {
    "mean" : 10.0,
    "distrib_model" : "exponential", # exponential, uniform, normal
    "prob_delay_vehicle" : 0.6, # 車輛回放舊資料的機率
    "prob_delay_tls" : 0.12, # tls 回放舊資料的機率
    "max_delay_steps" : 45, # 最大延遲步數
}

# NUM_VEHICLES = 1600
NUM_VEHICLES = 2800
MOCK_PROBABILITY = 0.8
mock_list = random.sample(range(NUM_VEHICLES), round(NUM_VEHICLES * MOCK_PROBABILITY))

# -----------------------------
# MQTT Setting
# -----------------------------
SIMULATE_ON_MQTT = True
BROKER_HOST = config["MQTT_BROKER"]["IP"]
BROKER_PORT = config["MQTT_BROKER"]["port"]
TOPIC_FRAME = "ETA-LLM/frame"
TOPIC_CONTROL = "ETA-LLM/control"

control_q = queue.Queue(maxsize=1000)

parser = argparse.ArgumentParser()
parser.add_argument("--map", default="map_hospital_physical/", help="Map name to simulate")
args = parser.parse_args()
simulate_map = args.map

sumoBinary = "sumo-gui"
# sumoBinary = "sumo"
sumoCmd = [sumoBinary, "-c", f"{simulate_map}/osm.sumocfg", "--step-length", "1", "--log", "log.txt"]

tls_control = {}
delay_samples = []

def sample_delay_seconds():
    """
    Sample delay in seconds according to DELAY_MODEL and DELAY_PARAMS.
    """
    if DELAY_PARAMS["distrib_model"] == "constant":
        return float(DELAY_PARAMS.get("value", 1.0))
    if DELAY_PARAMS["distrib_model"] == "uniform":
        a = float(DELAY_PARAMS.get("min", 0.0))
        b = float(DELAY_PARAMS.get("max", 2.0))
        return RNG.uniform(a, b)
    if DELAY_PARAMS["distrib_model"] == "exponential":
        mean = float(DELAY_PARAMS.get("mean", 1.0))
        return RNG.expovariate(1.0 / max(mean, 1e-9))
    if DELAY_PARAMS["distrib_model"] == "bimodal":
        p_small = float(DELAY_PARAMS.get("p_small", 0.8))
        if RNG.random() < p_small:
            return RNG.uniform(0.1, 0.5)
        else:
            return RNG.uniform(2.0, 5.0)

    return RNG.uniform(0.0, float(DELAY_PARAMS.get("max", 1.0)))

# def create_delayed_frame(current_frame: dict, history_deque: deque):
#     """
#     Return a new frame dict where some vehicles / tls entries are replaced by older versions.
#     - current_frame: frame just built by build_frame()
#     - history_deque: deque of previous frames (chronological)
#     Returns a deep-copied frame ready to publish.
#     """
    
#     # quick guard
#     if not DELAY_ENABLED or len(history_deque) == 0:
#         # annotate no delay metadata then return copy
#         out = copy.deepcopy(current_frame)
#         out["_injected_delay_info"] = []
#         return out
    
#     # Make base copy
#     out_frame = copy.deepcopy(current_frame)
    
#     # Record of what we changed
#     injected = []

#     departed_ids = list(current_frame.get("events", {}).get("departed_ids", []))
    
#     # ---- Vehicles ----
#     new_vehicles = []
#     for veh in current_frame.get("vehicles", []):
#         vid = veh.get("veh_id")
#         if vid in departed_ids:
#             # vehicle just appear, don't delay
#             cur_v = copy.deepcopy(veh)
#             cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#             cur_v["_delay_s"] = 0.0
#             new_vehicles.append(cur_v)
#             continue
        
#         elif vid in delay_table and delay_table[vid].get("correct_time", -1) >= current_frame["sim_time"]:
#             continue
#         elif vid in delay_table and delay_table[vid].get("correct_time", -1) != -1 and delay_table[vid].get("correct_time", -1) < current_frame["sim_time"]:
#             cur_v = copy.deepcopy(delay_table[vid]["delay_frame_info"])
#             cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#             cur_v["_delay_s"] = delay_table[vid]["_delay_s"]
#             # new_vehicles.append(cur_v)
#             del delay_table[vid]
#             continue
#         elif RNG.random() < DELAY_PARAMS["prob_delay_vehicle"]:
#             # sample delay seconds and convert to steps
#             dsec = sample_delay_seconds()
#             dsteps = int(round(dsec))
#             dsteps = min(dsteps, int(DELAY_PARAMS["max_delay_steps"]))
#             delay_samples.append(dsteps)
#             if dsteps <= 0:
#                 cur_v = copy.deepcopy(veh)
#                 cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#                 cur_v["_delay_s"] = 0.0
#                 new_vehicles.append(cur_v)
#                 continue
#             else:
#                 if vid not in delay_table:
#                     delay_table[vid] = {}
#                 delay_table[vid]["correct_time"] = current_frame["sim_time"] + dsteps - 1
#                 delay_table[vid]["delay_frame_info"] = copy.deepcopy(veh)
#                 delay_table[vid]["_delay_s"] = dsteps
#                 continue
#             # target_idx = max(0, latest_idx - dsteps)
#             # hist_frame = history_deque[target_idx]
#             # hist_v = find_vehicle_in_frame(hist_frame, vid)
#             # if hist_v is not None:
#             #     used_v = copy.deepcopy(hist_v)
#             #     used_v["_orig_sim_time"] = hist_frame.get("sim_time")
#             #     used_v["_delay_s"] = dsteps
#             #     injected.append({"type": "vehicle", "veh_id": vid, "delay_s": used_v["_delay_s"], "from_sim_time": used_v["_orig_sim_time"]})
#             #     new_vehicles.append(used_v)
#             #     continue
#             # else: fallthrough to use current veh (no historical match)
#         # default: use current
#         else:
#             cur_v = copy.deepcopy(veh)
#             cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#             cur_v["_delay_s"] = 0.0
#             new_vehicles.append(cur_v)

#     out_frame["vehicles"] = new_vehicles

#     # ---- TLS ----
#     # new_tls = []
#     # for tls in current_frame.get("tls", []):
#     #     tid = tls.get("tls_id")
#     #     if RNG.random() < DELAY_PARAMS["prob_delay_tls"]:
#     #         dsec = sample_delay_seconds()
#     #         dsteps = int(round(dsec))
#     #         dsteps = min(dsteps, int(DELAY_PARAMS["max_delay_steps"]))
#     #         target_idx = max(0, latest_idx - dsteps)
#     #         hist_frame = history_deque[target_idx]
#     #         hist_t = find_tls_in_frame(hist_frame, tid)
#     #         if hist_t is not None:
#     #             used_t = copy.deepcopy(hist_t)
#     #             used_t["_orig_sim_time"] = hist_frame.get("sim_time")
#     #             used_t["_delay_s"] = dsteps
#     #             injected.append({"type": "tls", "tls_id": tid, "delay_s": used_t["_delay_s"], "from_sim_time": used_t["_orig_sim_time"]})
#     #             new_tls.append(used_t)
#     #             continue
#     #     cur_t = copy.deepcopy(tls)
#     #     cur_t["_orig_sim_time"] = current_frame.get("sim_time")
#     #     cur_t["_delay_s"] = 0.0
#     #     new_tls.append(cur_t)

#     # out_frame["tls"] = new_tls
#     out_frame["tls"] = current_frame.get("tls", [])

#     # Include metadata of what we injected (for analysis)
#     out_frame["_injected_delay_info"] = injected
#     return out_frame

# def create_delayed_frame(current_frame: dict, history_deque: deque):
#     # quick guard
#     if not DELAY_ENABLED or len(history_deque) == 0:
#         # annotate no delay metadata then return copy
#         out = copy.deepcopy(current_frame)
#         out["_injected_delay_info"] = []
#         return out
    
#     # Make base copy
#     out_frame = copy.deepcopy(current_frame)
    
#     # Record of what we changed
#     injected = []

#     departed_ids = list(current_frame.get("events", {}).get("departed_ids", []))
    
#     # ---- Vehicles ----
#     new_vehicles = []
#     for veh in current_frame.get("vehicles", []):
#         vid = veh.get("veh_id")
#         if vid in departed_ids:
#             # vehicle just appear, don't delay
#             cur_v = copy.deepcopy(veh)
#             cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#             cur_v["_delay_s"] = 0.0
#             new_vehicles.append(cur_v)
#             continue
        
#         elif RNG.random() < DELAY_PARAMS["prob_delay_vehicle"]:
#             continue
#         else:
#             cur_v = copy.deepcopy(veh)
#             cur_v["_orig_sim_time"] = current_frame.get("sim_time")
#             cur_v["_delay_s"] = 0.0
#             new_vehicles.append(cur_v)

#     out_frame["vehicles"] = new_vehicles
    
#     out_frame["tls"] = current_frame.get("tls", [])

#     # Include metadata of what we injected (for analysis)
#     out_frame["_injected_delay_info"] = injected
#     return out_frame

def create_mock_frame(current_frame: dict, history_deque: deque):
    # Make base copy
    out_frame = copy.deepcopy(current_frame)
    
    # Record of what we changed
    injected = []

    departed_ids = list(current_frame.get("events", {}).get("departed_ids", []))
    departed_ids = [vid for vid in departed_ids if vid not in mock_list or traci.vehicle.getTypeID(vid) == "emergency"]
    
    # ---- Vehicles ----
    new_vehicles = []
    for veh in current_frame.get("vehicles", []):
        vid = veh.get("veh_id")
        if traci.vehicle.getTypeID(vid) == "emergency" or int(vid) not in mock_list:
            # print("Updating vehicle:", vid)
            cur_v = copy.deepcopy(veh)
            cur_v["_orig_sim_time"] = current_frame.get("sim_time")
            cur_v["_delay_s"] = 0.0
            new_vehicles.append(cur_v)
        else:
            continue

    out_frame["vehicles"] = new_vehicles
    
    out_frame["tls"] = current_frame.get("tls", [])

    # Include metadata of what we injected (for analysis)
    out_frame["_injected_delay_info"] = injected
    return out_frame


def build_frame(sim_time: float, accum_departed: set, accum_arrived: set) -> dict:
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
        "departed_ids": list(accum_departed),
        "arrived_ids":  list(accum_arrived),
        "teleported_ids": list(traci.simulation.getStartingTeleportIDList())
    }

    # --- traffic lights snapshot ---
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
        "header" : "frame_info",
        "sim_time": int(sim_time),
        "vehicles": vehicles,
        "events": events,
        "tls": tls
    }

def get_tls_id_from_lane_id(lane_id):
    try:
        for tls_id in traci.trafficlight.getIDList():
            controlled_lanes = traci.trafficlight.getControlledLanes(tls_id)
            if lane_id in controlled_lanes:
                return tls_id
                
    except Exception as e:
        return None

    return None

# 把 target lane 的 traffic light phase 的狀態從 'g' 擴展到 'G'
def expand_to_uppercase_g(phase: str, target_index: int) -> str:
    states = list(phase)
    states[target_index] = 'G'
    i = target_index - 1
    while i >= 0 and states[i] == 'g':
        states[i] = 'G'
        i -= 1
    
    i = target_index + 1
    while i < len(states) and states[i] == 'g':
        states[i] = 'G'
        i += 1
    
    return ''.join(states)

def set_custom_phase(tls_id, phase, target_index):
    phase = expand_to_uppercase_g(phase, target_index)
    traci.trafficlight.setRedYellowGreenState(tls_id, phase)
    tls_control[tls_id] = (traci.simulation.getTime(), traci.trafficlight.getProgram(tls_id))

def apply_llm_signal_decision(decisions: dict, veh_id: str, eTAs: dict):
    def forceSignalControl_for_ambulance(tls_id, duration=10.0):
        route = traci.vehicle.getRoute(veh_id)

        if tls_id not in traci.trafficlight.getIDList():
            return
        
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)

        tls_controlled_edges = {(link[0], link[1]) for links in controlled_links for link in links}
        target_link_index = []
        
        from_edge = None
        to_edge = None
        for i, edge_candidate in enumerate(route):
            for tce in tls_controlled_edges:
                if i + 1 == len(route):
                    break
                
                if edge_candidate in tce[0] and route[i + 1] in tce[1]:
                    from_edge = tce[0]
                    to_edge = tce[1]
                    break
                
            if from_edge is not None:
                break
                
        if from_edge is None or to_edge is None:
            return
        
        for index, links in enumerate(controlled_links):
            for link in links:
                if from_edge == link[0]:
                    target_link_index.append(index)

        if target_link_index == []:
            return

        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            find_all_green = True
            for tli in target_link_index:
                if phase.state[tli] not in ['G', 'g']:
                    find_all_green = False
                    break
                
            if find_all_green:
                traci.trafficlight.setPhase(tls_id, i)
                traci.trafficlight.setPhaseDuration(tls_id, phaseDuration = min(duration, 50.0))
                return

    for _, tls_id in enumerate(decisions):
        sc = decisions[tls_id]["signal_change"]
        if sc["action"] == "ForceGreen":
            forceSignalControl_for_ambulance(tls_id, duration = eTAs[tls_id] + 5.0)

def apply_llm_CPA_decision(control_order: dict, veh_id: str):
    def forceSignalControl_for_CPA(lane_id):
        tls_id = get_tls_id_from_lane_id(lane_id)
        if tls_id is None:
            return
        controlled_links = traci.trafficlight.getControlledLinks(tls_id)

        target_link_index = []
        for index, links in enumerate(controlled_links):
            for link in links:
                if lane_id == link[0]:
                    target_link_index.append(index)
                
        if target_link_index == []:
            return
        
        logic = traci.trafficlight.getCompleteRedYellowGreenDefinition(tls_id)[0]
        for i, phase in enumerate(logic.getPhases()):
            find_all_green = True
            for tli in target_link_index:
                if phase.state[tli] not in ['G', 'g']:
                    find_all_green = False
                    break
                
            if find_all_green:
                traci.trafficlight.setPhase(tls_id, i)
                traci.trafficlight.setPhaseDuration(tls_id, phaseDuration = 30.0)
                return
            
    for blocking_lane in control_order:
        forceSignalControl_for_CPA(blocking_lane)

def drain_and_apply_controls():
    get_frame_ack = False
    while not get_frame_ack or not control_q.empty():
        try:
            body = control_q.get(timeout=0.01)
        except queue.Empty:
            continue

        try:
            control_type = body.get("type")
            # print("Got message:", body)
            if control_type == "llm_signal_decision":
                decisions = body.get("decisions", [])
                eTA = body.get("eTA", 0.0)
                apply_llm_signal_decision(decisions, body.get("veh_id"), eTA)
                continue
            elif control_type == "llm_CPA_decision":
                control_order = body.get("decisions", [])
                apply_llm_CPA_decision(control_order, body.get("veh_id"))
                continue
            elif control_type == "frame_ack":
                get_frame_ack = True
                
        except Exception as e:
            print("[CTRL] bad message:", body, "reason:", e)

def run():
    client_publish = None
    client_publish = mqttPUB.connect_mqtt(BROKER_HOST, BROKER_PORT, client_id="physical_publisher")
    client_subscribe = mqttSUB.connect_mqtt(BROKER_HOST, BROKER_PORT, TOPIC=TOPIC_CONTROL, client_id="physical_subscriber")
    mqttSUB.subscribe(client_subscribe, control_q, TOPIC_CONTROL)
    client_subscribe.loop_start()
    traci.start(sumoCmd)
    accum_departed = set()
    accum_arrived = set()
    while traci.simulation.getMinExpectedNumber() > 0:
        traci.simulationStep()
        time.sleep(0.1)
        accum_departed |= set(traci.simulation.getDepartedIDList())
        accum_arrived |= set(traci.simulation.getArrivedIDList())
        if int(traci.simulation.getTime()) % 10 == 0:
            frame = build_frame(traci.simulation.getTime(), accum_departed, accum_arrived)
            history.append(copy.deepcopy(frame))
            # pub_frame = create_delayed_frame(frame, history)
            pub_frame = create_mock_frame(frame, history)
            payload = json.dumps(pub_frame, separators=(",", ":"))
            client_publish.publish(TOPIC_FRAME, payload=payload, qos=1)
            drain_and_apply_controls()
            accum_departed.clear()
            accum_arrived.clear()
    
    stop_message = {"header" : "simulation ended"}
    payload = json.dumps(stop_message, separators=(",", ":"))
    client_publish.publish(TOPIC_FRAME, payload=payload, qos=1)

    if client_subscribe:
        client_subscribe.loop_stop()
        client_subscribe.disconnect()
    if client_publish:
        client_publish.loop_stop()
        client_publish.disconnect()
    traci.close()

    # with open(f"delay_samples_mean_{DELAY_PARAMS['mean']}_probV_{DELAY_PARAMS['prob_delay_vehicle']}.pkl", "wb") as f:
    #     pk.dump(delay_samples, f)

if __name__ == "__main__":
    run()