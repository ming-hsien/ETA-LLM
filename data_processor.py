import json
import random

from pathlib import Path
from datasets import load_dataset, concatenate_datasets, Dataset

data_dir = "data/gpt-oss-20b/map_hospital"
# files = ["general.jsonl", "sat.jsonl", "cpa.jsonl"]

general_data = Dataset.from_dict({"prompt" : [], "response" : []})
general_data = concatenate_datasets([general_data, load_dataset("json", data_files=str(Path(data_dir, "general.jsonl")))["train"]])

cases_v2 = {
    "green_cases": 0,
    "red_cases": 0,
    "yellow_cases": 0,
    
    "green_keep_current": 0,
    "yellow_keep_current": 0,
    "eta_less_than_remaining": 0, # ForceGreen
    "eta_greater_equal_remaining_fast": 0, # KeepCurrent
    "eta_greater_equal_remaining_slow_idx0": 0, # ForceGreen
    "eta_greater_equal_remaining_slow_non_idx0_low_upstream": 0, # KeepCurrent
    "eta_greater_equal_remaining_slow_non_idx0_high_upstream": 0, # ForceGreen
    "total_intersections": 0,
}

data_collector = {}
# save_path = Path(data_dir, "general_v2.jsonl")
save_path = Path(data_dir, "general_v3.jsonl")

def format_sft_entry(user_input, model_output):
    return {
        # "prompt": f"{user_input.strip()}\n{model_output.strip()}\n<end_of_turn>"
        "prompt": user_input.strip(),
        "response": model_output.strip()
    }

def write_jsonl(prompt, response, save_path):
    if type(response) is dict:
        response = json.dumps(response, indent=2)
    if type(prompt) is dict:
        prompt = json.dumps(prompt, indent=2)
    with open(save_path, "a", encoding="utf-8") as f:
        formatted = format_sft_entry(prompt, response)
        f.write(json.dumps(formatted, ensure_ascii=False) + "\n")

total = 2000
count = 0

def rebuild_general_data():
    def aug_eta_greater_equal_remaining_fast(n_data = 2000):
        example_reason_list = [
            "ETA {}s ≥ remaining {}s and speed {} m/s > 5s, signal will switch before arrival",
            "Vehicle speed {} m/s > 5s, ETA {}s > remaining red {}s, light will change before ambulance arrives",
            # "Fast approach (speed {} m/s), ETA {}s ≥ remaining {}s → signal will turn green naturally, keep current phase.",
            # "Although red now, ETA {}s > remaining {}s and speed {} m/s > 5s, ambulance won't reach before change",
            # "Current speed {} m/s, ETA {}s ≥ remaining red {}s → signal will switch in time, no forced green."
        ]
        aug_inputs = []
        aug_resps = []
        for i in range(n_data):
            aug_input = {
                "emergency_vehicle_present": True,
                "current_speed": round(random.uniform(5.5, 20), 3),
                "intersections_info" : []
            }
            tls_id = random.randint(0,50)
            distance = round(random.uniform(100, 500), 3)

            upstream_occupancy = round(random.uniform(0, 0.24), 3)
            downstream_occupancy = round(random.uniform(0, 0.24), 3)
            eta = round(distance / aug_input["current_speed"], 3)
            aug_traffic_data = {
                "tls_id": str(tls_id),
                "distance": distance,
                "tls_state": "red",
                "has_preemption_support": True,
                "remaining_signal_time": float(max(1, int(eta - random.uniform(1, 5)))),
                "upstream_occupancy": upstream_occupancy,
                "downstream_occupancy": downstream_occupancy,
                "eta": eta
            }
            aug_input["intersections_info"].append(aug_traffic_data)
            aug_inputs.append(aug_input)
            match i % len(example_reason_list):
                case 0:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "KeepCurrent",
                            "reason": example_reason_list[0].format(eta, aug_traffic_data["remaining_signal_time"], aug_input["current_speed"])
                        }
                    }
                    aug_resps.append(aug_response)
                case 1:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "KeepCurrent",
                            "reason": example_reason_list[1].format(aug_input["current_speed"], eta, aug_traffic_data["remaining_signal_time"])
                        }
                    }
                    aug_resps.append(aug_response)
                case 2:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "KeepCurrent",
                            "reason": example_reason_list[2].format(aug_input["current_speed"], eta, aug_traffic_data["remaining_signal_time"])
                        }
                    }
                    aug_resps.append(aug_response)
                case 3:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "KeepCurrent",
                            "reason": example_reason_list[3].format(eta, aug_traffic_data["remaining_signal_time"], aug_input["current_speed"])
                        }
                    }
                    aug_resps.append(aug_response)
                case 4:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "KeepCurrent",
                            "reason": example_reason_list[4].format(aug_input["current_speed"], eta, aug_traffic_data["remaining_signal_time"])
                        }
                    }
                    aug_resps.append(aug_response)
            # print(aug_input)
            # print("--------------------------------------------")
            # print(aug_response)
            # print("============================================")
        return aug_inputs, aug_resps
    
    def aug_eta_less_than_remaining(n_data = 2000):
        example_reason_list = [
            "ETA {}s < remaining {}s, speed {} m/s → ambulance will arrive before red ends, forcing green for passage.",
            "Red has {}s left, ETA only {}s → vehicle arrives too soon, green must be forced.",
            "ETA {}s < {}s remaining → ambulance needs immediate clearance, forcing green."
        ]
        aug_inputs = []
        aug_resps = []
        for i in range(n_data):
            aug_input = {
                "emergency_vehicle_present": True,
                "current_speed": round(random.uniform(5.5, 20), 3),
                "intersections_info" : []
            }
            tls_id = random.randint(0,50)
            distance = round(random.uniform(100, 500), 3)

            remaining_signal_time = random.randint(5, 30)
            upstream_occupancy = round(random.uniform(0, 0.24), 3)
            downstream_occupancy = round(random.uniform(0, 0.24), 3)
            eta = round(distance / aug_input["current_speed"], 3)
            aug_traffic_data = {
                "tls_id": str(tls_id),
                "distance": distance,
                "tls_state": "red",
                "has_preemption_support": True,
                "remaining_signal_time": float(int(eta + random.uniform(1, 5))),
                "upstream_occupancy": upstream_occupancy,
                "downstream_occupancy": downstream_occupancy,
                "eta": eta
            }
            aug_input["intersections_info"].append(aug_traffic_data)
            aug_inputs.append(aug_input)
            match i % len(example_reason_list):
                case 0:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "ForceGreen",
                            "reason": example_reason_list[0].format(eta, aug_traffic_data["remaining_signal_time"], aug_input["current_speed"])
                        }
                    }
                    aug_resps.append(aug_response)
                case 1:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "ForceGreen",
                            "reason": example_reason_list[1].format(aug_traffic_data["remaining_signal_time"], eta)
                        }
                    }
                    aug_resps.append(aug_response)
                case 2:
                    aug_response = {
                        str(tls_id) : {
                            "signal_change": "ForceGreen",
                            "reason": example_reason_list[2].format(eta, aug_traffic_data["remaining_signal_time"])
                        }
                    }
                    aug_resps.append(aug_response)

            # print(aug_input)
            # print("--------------------------------------------")
            # print(aug_response)
            # print("============================================")
        return aug_inputs, aug_resps
    
    for k, item in enumerate(general_data):
        prompt = item['prompt']
        response = item['response']
        
        instruction = prompt.split("Input:")[0] + "Input:"
        input_ = prompt.split("Input:")[1].split("Example Output (your result should follow this structure, but with new content):")[0]
        example = "Example Output (your result should follow this structure, but with new content):" + prompt.split("Input:")[1].split("Example Output (your result should follow this structure, but with new content):")[1]
        
        input_ = json.loads(input_.strip())
        response = json.loads(response.strip())
        speed = input_["current_speed"]
        
        new_input = {
            "emergency_vehicle_present": True,
            "current_speed": speed,
            "intersections_info" : []
        }
        new_response = {}
        
        if speed <= 5.0:
            cases_v2["total_intersections"] += len(input_["intersections_info"])
            for i, intersection in enumerate(input_["intersections_info"]):
                distance = intersection["distance"]
                eta = distance / speed if speed > 0 else float('inf')
                if intersection["tls_state"] == "green":
                    if cases_v2["green_keep_current"] < 2500 or i == 0:
                        new_input["intersections_info"].append({
                            "tls_id": intersection["tls_id"],
                            "distance": intersection["distance"],
                            "tls_state": intersection["tls_state"],
                            "has_preemption_support": intersection["has_preemption_support"],
                            "remaining_signal_time": intersection["remaining_signal_time"],
                            "upstream_occupancy": intersection["upstream_occupancy"],
                            "downstream_occupancy": intersection["downstream_occupancy"],
                            "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                        })
                        new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                        cases_v2["green_cases"] += 1
                        cases_v2["green_keep_current"] += 1               
                    
                elif intersection["tls_state"] == "yellow":
                    new_input["intersections_info"].append({
                            "tls_id": intersection["tls_id"],
                            "distance": intersection["distance"],
                            "tls_state": intersection["tls_state"],
                            "has_preemption_support": intersection["has_preemption_support"],
                            "remaining_signal_time": intersection["remaining_signal_time"],
                            "upstream_occupancy": intersection["upstream_occupancy"],
                            "downstream_occupancy": intersection["downstream_occupancy"],
                            "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                        })
                    new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                    cases_v2["yellow_cases"] += 1
                    cases_v2["yellow_keep_current"] += 1
                    
                elif intersection["tls_state"] == "red":
                    cases_v2["red_cases"] += 1
                    remaining_time = intersection["remaining_signal_time"]
                    if eta < remaining_time:
                        new_input["intersections_info"].append({
                            "tls_id": intersection["tls_id"],
                            "distance": intersection["distance"],
                            "tls_state": intersection["tls_state"],
                            "has_preemption_support": intersection["has_preemption_support"],
                            "remaining_signal_time": intersection["remaining_signal_time"],
                            "upstream_occupancy": intersection["upstream_occupancy"],
                            "downstream_occupancy": intersection["downstream_occupancy"],
                            "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                        })
                        new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                        cases_v2["eta_less_than_remaining"] += 1
                    elif eta >= remaining_time:
                        if speed > 5.0:
                            cases_v2["eta_greater_equal_remaining_fast"] += 1
                        elif speed <= 5.0:
                            if i == 0:
                                new_input["intersections_info"].append({
                                    "tls_id": intersection["tls_id"],
                                    "distance": intersection["distance"],
                                    "tls_state": intersection["tls_state"],
                                    "has_preemption_support": intersection["has_preemption_support"],
                                    "remaining_signal_time": intersection["remaining_signal_time"],
                                    "upstream_occupancy": intersection["upstream_occupancy"],
                                    "downstream_occupancy": intersection["downstream_occupancy"],
                                    "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                                })
                                new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                                cases_v2["eta_greater_equal_remaining_slow_idx0"] += 1
                            elif i != 0:
                                if intersection["upstream_occupancy"] < 0.25:
                                    if cases_v2["eta_greater_equal_remaining_slow_non_idx0_low_upstream"] < 2500:
                                        new_input["intersections_info"].append({
                                            "tls_id": intersection["tls_id"],
                                            "distance": intersection["distance"],
                                            "tls_state": intersection["tls_state"],
                                            "has_preemption_support": intersection["has_preemption_support"],
                                            "remaining_signal_time": intersection["remaining_signal_time"],
                                            "upstream_occupancy": intersection["upstream_occupancy"],
                                            "downstream_occupancy": intersection["downstream_occupancy"],
                                            "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                                        })
                                        new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                                        cases_v2["eta_greater_equal_remaining_slow_non_idx0_low_upstream"] += 1
                                else:
                                    new_input["intersections_info"].append({
                                            "tls_id": intersection["tls_id"],
                                            "distance": intersection["distance"],
                                            "tls_state": intersection["tls_state"],
                                            "has_preemption_support": intersection["has_preemption_support"],
                                            "remaining_signal_time": intersection["remaining_signal_time"],
                                            "upstream_occupancy": intersection["upstream_occupancy"],
                                            "downstream_occupancy": intersection["downstream_occupancy"],
                                            "eta" : intersection["distance"] / speed if speed > 0 else float('inf')
                                        })
                                    new_response[intersection["tls_id"]] = response[intersection["tls_id"]]
                                    cases_v2["eta_greater_equal_remaining_slow_non_idx0_high_upstream"] += 1
                                    
        if len(new_response) == 0 or len(new_input["intersections_info"]) == 0:
            continue

        # write_jsonl(instruction + "\n" + json.dumps(new_input, indent=2) + "\n" + example, json.dumps(new_response, indent=2), save_path)
        # if k % 1000 == 0:
        #     print(new_input)
        #     print(new_response)
        if cases_v2["green_keep_current"] >= 2500 and cases_v2["eta_greater_equal_remaining_slow_non_idx0_low_upstream"] >= 2500 and cases_v2["eta_greater_equal_remaining_slow_idx0"] == 2349:
            break
    
    # if cases_v2["eta_greater_equal_remaining_fast"] < total:
    #     aug_inputs, aug_resps = aug_eta_greater_equal_remaining_fast(total - cases_v2["eta_greater_equal_remaining_fast"])
    #     for aug_input, aug_response in zip(aug_inputs, aug_resps):
    #         write_jsonl(instruction + "\n" + json.dumps(aug_input, indent=2) + "\n" + example, json.dumps(aug_response, indent=2), save_path)
    #         continue
    #     cases_v2["eta_greater_equal_remaining_fast"] += (total - cases_v2["eta_greater_equal_remaining_fast"])
    #     cases_v2["total_intersections"] += (total - cases_v2["eta_greater_equal_remaining_fast"])
    
    # if cases_v2["eta_less_than_remaining"] < total:
    #     aug_inputs, aug_resps = aug_eta_less_than_remaining(total - cases_v2["eta_less_than_remaining"])
    #     for aug_input, aug_response in zip(aug_inputs, aug_resps):
    #         write_jsonl(instruction + "\n" + json.dumps(aug_input, indent=2) + "\n" + example, json.dumps(aug_response, indent=2), save_path)
    #         continue
    #     cases_v2["eta_less_than_remaining"] += (total - cases_v2["eta_less_than_remaining"])
    #     cases_v2["total_intersections"] += (total - cases_v2["eta_less_than_remaining"])
    
    print("Rebuild finished. Save to", save_path)
    
rebuild_general_data()
for k, v in cases_v2.items():
    print(f"{k}: {v}")
