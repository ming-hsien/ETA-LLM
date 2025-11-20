def validate_signal_decision(traffix_ctx, tls_id):
    """
    Rule-based logic to verify LLM decision for traffic signal control.
    Returns expected_action: "ForceGreen" or "KeepCurrent"
    """

    emg_info = traffix_ctx["emg_info"]
    intersections_info = traffix_ctx["intersections_info"]
    current_speed = emg_info["current_speed"]
    
    eTA = 0.0
    current_state = ""
    remaining_time = 0.0
    up_stream_occupancy = 0.0
    down_stream_occupancy = 0.0
    has_preemption_support = False
    ith_idx = -1
    for i, intersection in enumerate(intersections_info):
        if intersection["tls_id"] == tls_id:
            distance = intersection["distance"]
            current_state = intersection["tls_state"]
            has_preemption_support = intersection["has_preemption_support"]
            remaining_time = intersection["remaining_signal_time"]
            upstream_occupancy = intersection["upstream_occupancy"]
            downstream_occupancy = intersection["downstream_occupancy"]
            if current_speed > 0:
                eTA = distance / current_speed
            else:
                eTA = float('inf')
            ith_idx = i
            break
    
    if not has_preemption_support:
        return "KeepCurrent"
    
    if current_state == "green" or current_state == "Green light for going straight":
        return "KeepCurrent"
    elif current_state == "red":
        if eTA < remaining_time:
            return "ForceGreen"
        elif eTA >= remaining_time:
            if current_speed > 5.0:
                return "KeepCurrent"
            elif current_speed <= 5.0:
                if ith_idx == 0:
                    return "ForceGreen"
                elif upstream_occupancy < 0.25:
                    return "KeepCurrent"
                else:
                    return "ForceGreen"
            else:
                return "ForceGreen"
        else:
            return "ForceGreen"
    elif current_state == "yellow":
        return "KeepCurrent"
    
    return "KeepCurrent"