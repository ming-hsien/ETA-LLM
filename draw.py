import matplotlib.pyplot as plt


def plot_impact_of_AI_signal_control():
    # Data for the bar chart
    categories = ['No AI Signal Control', 'With AI Signal Control']
    travel_times = [30, 20]  # Example travel times in minutes

    # Create the bar chart
    plt.figure(figsize=(8, 6))
    bars = plt.bar(categories, travel_times, color=['red', 'green'])

    # Add title and labels
    plt.title('Impact of AI Signal Control on Travel Time')
    plt.ylabel('Average Travel Time (minutes)')
    plt.ylim(0, 40)

    # Add value labels on top of bars
    for bar in bars:
        yval = bar.get_height()
        plt.text(bar.get_x() + bar.get_width()/2, yval + 1, yval, ha='center', va='bottom')

    # Show the plot
    plt.show()


def plot_model_performance_comparison():
    # Data for the bar chart
    models = ['Baseline Model', 'Enhanced Model']
    accuracies = [75, 90]  # Example accuracy percentages

    # Create the bar chart
    plt.figure(figsize=(8, 6))
    bars = plt.bar(models, accuracies, color=['blue', 'orange'])

    # Add title and labels
    plt.title('Model Performance Comparison')
    plt.ylabel('Accuracy (%)')
    plt.ylim(0, 100)

    # Add value labels on top of bars
    for bar in bars:
        yval = bar.get_height()
        plt.text(bar.get_x() + bar.get_width()/2, yval + 1, yval, ha='center', va='bottom')

    # Show the plot
    plt.show()

def plot_network_impact_analysis():
    # Data for the bar chart
    scenarios = ['Without AI Control', 'With AI Control']
    congestion_levels = [80, 50]  # Example congestion levels in percentage

    # Create the bar chart
    plt.figure(figsize=(8, 6))
    bars = plt.bar(scenarios, congestion_levels, color=['purple', 'cyan'])

    # Add title and labels
    plt.title('Network Impact Analysis')
    plt.ylabel('Congestion Level (%)')
    plt.ylim(0, 100)

    # Add value labels on top of bars
    for bar in bars:
        yval = bar.get_height()
        plt.text(bar.get_x() + bar.get_width()/2, yval + 1, yval, ha='center', va='bottom')

    # Show the plot
    plt.show()
    
# import ast
# f = open("logger/map_hospital_238.log")
# l = f.readlines()
# l = [line.split("LLM Decision : ")[-1].strip() for line in l if "LLM Decision" in line]
# count = 0
# for i in l:
#     data = ast.literal_eval(i)
#     count += len(data.keys())
# f.close()
# print(count)

def eval():
    # Scenario 1: 
    # ETA-LLM : 格式準確率:97.6% 決策邏輯通過率: 93.1% 
    # travel_time = [131,151,321,591,131,441]
    # waiting_time = [6,17,60,61,44,6]
    
    # # Oss-gpt-20B : 格式準確率:100% 決策邏輯通過率: 100%
    # travel_time = [131,151,301,631,161,161]
    # waiting_time = [6,15,56,30,30,11]
    # # Gemma-3-27B : 格式準確率:100% 決策邏輯通過率: 72.8%
    # travel_time = [181,161,181,311,91,1481]
    # waiting_time = [36,20,8,30,15,50]
    # # Scenario 2:
    # # ETA-LLM : 格式準確率:97.1% 決策邏輯通過率: 89.1%
    # travel_time = [161,141,151,631,161,211,751,371]
    # waiting_time = [20,0,6,34,13,24,9,12]
    # # Oss-gpt-20B : 格式準確率:100% 決策邏輯通過率: 100%
    # travel_time = [161,171,171,251,261,151,1060,551]
    # waiting_time = [22,3,23,29,19,7,14,10] 
    # # Gemma-3-27B : 格式準確率:100% 決策邏輯通過率: 76.2%
    # travel_time = [171,271,181,231,451,271,931,631]
    # waiting_time = [17,26,12,14,49,23,18,12]
    # # Scenario 3:
    # # ETA-LLM : 格式準確率:97% 決策邏輯通過率: 90.2%
    # travel_time = [181,331,281,151,561,411,141]
    # waiting_time = [7,42,12,68,9,9,14]
    # # Oss-gpt-20B : 格式準確率:100% 決策邏輯通過率: 100%
    # travel_time = [181,321,491,151,451,581,231]
    # waiting_time = [7,14,31,69,0,24,14]
    # # Gemma-3-27B : 格式準確率:100% 決策邏輯通過率: 78%
    # travel_time = [201,591,721,201,1060,461,551]
    # waiting_time = [16,48,43,62,8,41,43]
    
    scenarios = {
        "Scenario 1": {
            "ETA-LLM": {
                "travel": [131,151,321,591,131,441],
                "waiting": [6,17,60,61,44,6],
                "format_acc": 97.6, "logic_pass": 93.1,
            },
            "Oss-gpt-20B": {
                "travel": [131,151,301,631,161,161],
                "waiting": [6,15,56,30,30,11],
                "format_acc": 100.0, "logic_pass": 100.0,
            },
            "Gemma-3-27B": {
                "travel": [181,161,181,311,91,1481],
                "waiting": [36,20,8,30,15,50],
                "format_acc": 100.0, "logic_pass": 72.8,
            },
        },
        "Scenario 2": {
            "ETA-LLM": {
                "travel": [161,141,151,631,161,211,751,371],
                "waiting": [20,0,6,34,13,24,9,12],
                "format_acc": 97.1, "logic_pass": 89.1,
            },
            "Oss-gpt-20B": {
                "travel": [161,171,171,251,261,151,1060,551],
                "waiting": [22,3,23,29,19,7,14,10],
                "format_acc": 100.0, "logic_pass": 100.0,
            },
            "Gemma-3-27B": {
                "travel": [171,271,181,231,451,271,931,631],
                "waiting": [17,26,12,14,49,23,18,12],
                "format_acc": 100.0, "logic_pass": 76.2,
            },
        },
        "Scenario 3": {
            "ETA-LLM": {
                "travel": [181,331,281,151,561,411,141],
                "waiting": [7,42,12,68,9,9,14],
                "format_acc": 97.0, "logic_pass": 90.2,
            },
            "Oss-gpt-20B": {
                "travel": [181,321,491,151,451,581,231],
                "waiting": [7,14,31,69,0,24,14],
                "format_acc": 100.0, "logic_pass": 100.0,
            },
            "Gemma-3-27B": {
                "travel": [201,591,721,201,1060,461,551],
                "waiting": [16,48,43,62,8,41,43],
                "format_acc": 100.0, "logic_pass": 78.0,
            },
        },
    }
    ETA = [[],[]]
    Oss = [[],[]]
    Gemma = [[],[]]
    for i in range(1,4):
        ETA[0] += scenarios["Scenario {}".format(i)]["ETA-LLM"]["travel"]
        ETA[1] += scenarios["Scenario {}".format(i)]["ETA-LLM"]["waiting"]
        Oss[0] += scenarios["Scenario {}".format(i)]["Oss-gpt-20B"]["travel"]
        Oss[1] += scenarios["Scenario {}".format(i)]["Oss-gpt-20B"]["waiting"]
        Gemma[0] += scenarios["Scenario {}".format(i)]["Gemma-3-27B"]["travel"]
        Gemma[1] += scenarios["Scenario {}".format(i)]["Gemma-3-27B"]["waiting"]
    for i in range(1,4):
        print("Scenario {}".format(i))
        print("ETA-LLM:", sum(scenarios["Scenario {}".format(i)]["ETA-LLM"]["travel"]) / len(scenarios["Scenario {}".format(i)]["ETA-LLM"]["travel"]))
        print("Oss-GPT-20B:", sum(scenarios["Scenario {}".format(i)]["Oss-gpt-20B"]["travel"]) / len(scenarios["Scenario {}".format(i)]["Oss-gpt-20B"]["travel"]))
        print("Gemma-3-27B-it:", sum(scenarios["Scenario {}".format(i)]["Gemma-3-27B"]["travel"]) / len(scenarios["Scenario {}".format(i)]["Gemma-3-27B"]["travel"]))
        
    print(sum(Oss[0]) / len(Oss[0]))
    print(sum(Gemma[0]) / len(Gemma[0]))
    print(sum(ETA[0]) / len(ETA[0]))
    print(sum(Oss[1]) / len(Oss[1]))
    print(sum(Gemma[1]) / len(Gemma[1]))
    print(sum(ETA[1]) / len(ETA[1]))

    ETA_d = {
        "QueryCount" : [205,272,200],
        "ParseFailed": [5,8,6],
        "ValidateFailed" : [22,45,38],
        "IntersecDecisionCount" : [317,412,389]
    }

    Oss_d = {
        "QueryCount" : [],
        "ParseFailed": [],
        "ValidateFailed" : [],
        "IntersecDecisionCount" : []
    }

    Gemma_d = {
        "QueryCount" : [236,414,491],
        "ParseFailed": [0,0,0],
        "ValidateFailed" : [79,167,174],
        "IntersecDecisionCount" : [290,701,791]
    }

    print("ETA格式正確率:{}%".format((sum(ETA_d["QueryCount"]) - sum(ETA_d["ParseFailed"])) / sum(ETA_d["QueryCount"]) * 100))
    print("ETA邏輯正確性:{}%".format((sum(ETA_d["IntersecDecisionCount"]) - sum(ETA_d["ValidateFailed"])) / sum(ETA_d["IntersecDecisionCount"]) *100))
    print("Oss格式正確率:100%")
    print("Oss邏輯正確性:100%")
    print("Gemma格式正確率:{}%".format((sum(Gemma_d["QueryCount"]) - sum(Gemma_d["ParseFailed"])) / sum(Gemma_d["QueryCount"])*100))
    print("Gemma邏輯正確性:{}%".format((sum(Gemma_d["IntersecDecisionCount"]) - sum(Gemma_d["ValidateFailed"])) / sum(Gemma_d["IntersecDecisionCount"])*100))

def plot_simulation_1_to_3():
    import matplotlib.pyplot as plt
    import numpy as np

    # Scenario 1
    no_signal_1 = [101,201,701,4201,101,1801]
    safe_switch_1 = [101,301,1201,2601,101,301]
    eta_llm_1 = [131,151,321,591,131,441]
    ids_1 = ["A1","A2","A3","A4","A5","A6"]

    # Scenario 2
    no_signal_2 = [281,281,311,371,391,881,1841,1131]
    safe_switch_2 = [191,201,351,541,1361,141,2431,2141]
    eta_llm_2 = [161,141,151,631,161,211,751,371]
    ids_2 = ["A1","A2","A3","A4","A5","A6","A7","A8"]

    # Scenario 3
    no_signal_3 = [471,811,1911,601,2041,581,631]
    safe_switch_3 = [291,731,1241,461,1301,1721,751]
    eta_llm_3 = [181,331,281,151,561,411,141]
    ids_3 = ["A1","A2","A3","A4","A5","A6","A7"]

    # 畫圖 function
    def plot_scenario(title, ids, no_signal, safe_switch, eta_llm):
        x = np.arange(len(ids))
        width = 0.25
        plt.figure(figsize=(10,6))
        plt.bar(x - width, no_signal, width, label="No Signal Control")
        plt.bar(x, safe_switch, width, label="Safe Switch")
        plt.bar(x + width, eta_llm, width, label="ETA-LLM")

        plt.title(f"{title}: Travel Time Comparison")
        plt.xlabel("Emergency Vehicle ID")
        plt.ylabel("Travel Time (s)")
        plt.xticks(x, ids)
        plt.legend()
        plt.tight_layout()
        plt.show()
        plt.savefig(f"{title.replace(' ', '_').lower()}_travel_time_comparison.png")

    # 畫三張圖
    plot_scenario("Scenario 1", ids_1, no_signal_1, safe_switch_1, eta_llm_1)
    plot_scenario("Scenario 2", ids_2, no_signal_2, safe_switch_2, eta_llm_2)
    plot_scenario("Scenario 3", ids_3, no_signal_3, safe_switch_3, eta_llm_3)


def test():
    Normal = [161,171,171,251,261,151,1061,551]
    mock_Probability_02 = [381,141,341,221,391,231,501,1651]
    mock_Probability_02_GreenShields = [381,141,711,681,951,1121,611,1961]

    mock_Probability_04 = [371,151,321,311,1061,291,801,2511]
    mock_Probability_04_GreenShields = [371,141,271,661,1151,1041,831,1651]

    mock_Probability_06 = [331,241,331,1501,2481,831,1291,1321]
    mock_Probability_06_GreenShields = [381,141,581,451,1031,251,481,1261]

    mock_Probability_08 = [331,141,381,1151,2181,1261,611,2171]
    mock_Probability_08_GreenShields = [351,131,801,761,1831,761,601,1281]
    
    print("Normal:", sum(Normal) / len(Normal))
    print("mock_Probability_02:", sum(mock_Probability_02) / len(mock_Probability_02))
    print("mock_Probability_02_GreenShields:", sum(mock_Probability_02_GreenShields) / len(mock_Probability_02_GreenShields))
    print("mock_Probability_04:", sum(mock_Probability_04) / len(mock_Probability_04))
    print("mock_Probability_04_GreenShields:", sum(mock_Probability_04_GreenShields) / len(mock_Probability_04_GreenShields))
    print("mock_Probability_06:", sum(mock_Probability_06) / len(mock_Probability_06))
    print("mock_Probability_06_GreenShields:", sum(mock_Probability_06_GreenShields) / len(mock_Probability_06_GreenShields))
    print("mock_Probability_08:", sum(mock_Probability_08) / len(mock_Probability_08))
    print("mock_Probability_08_GreenShields:", sum(mock_Probability_08_GreenShields) / len(mock_Probability_08_GreenShields))

# plot_simulation_1_to_3()
# eval()
# test()