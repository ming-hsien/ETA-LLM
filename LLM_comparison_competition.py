import random
from tqdm import tqdm
import json
import time

from query_llm import generate

def get_two_random_numbers():
    i = random.randint(1, 3)
    n1 = round(random.random() * pow(10, i), random.randint(1, 10))

    n2 = float(random.randint(1, 10))
    return n1, n2

def parse_result(result):
    result = result.rstrip()
    try:
        return json.loads(result)
    except:
        # 嘗試提取中括號部分
        start, end = result.rfind("["), result.rfind("]")
        if start != -1 and end != -1:
            try:
                return json.loads(result[start:end+1])
            except:
                print("error", result)
                return []
        print("error", result)
        return []

competitors = ["openai/gpt-oss-20b", "gemma-3-27b-it", "inference"]
rounds = 2000

with tqdm(total=rounds) as pbar:
    while rounds > 0:
        n1s, n2s = [], []
        answer = []
        scores = {competitors[0]: [], competitors[1]: [], competitors[2] : []}
        # prompt = "You are a master of number comparison. Please compare all pairs of numbers and return ONLY a valid JSON array []. Each element must be the larger value of each pair. Do not return any text other than the array! Input pairs: {}, Your answer(an array): "
        prompt = """
            You are a master of number comparison.

            Rules (read carefully):
            1) Input is a list of pairs (a, b).
            2) Output MUST be ONE valid JSON array of length N (N = number of pairs).
            3) Each element is the larger numeric value of the corresponding pair.
            4) Do NOT include any text, labels, objects, or extra arrays. Output the array only.
            5) No keys, no mapping, no explanations.

            Example:
            Input: [(1.2, 5), (10, 0.1)]
            Output: [5, 10]

            Now solve:
            Input pairs: {}
            Return ONLY the JSON array. Array length MUST be N.
        """

        count = min(20, rounds)
        rounds -= count
        for i in range(count):
            n1, n2 = get_two_random_numbers()
            n1s.append(n1)
            n2s.append(n2)
            answer.append(max(n1, n2))

        prompt = prompt.format(list(zip(n1s, n2s)))
        result = generate(prompt, model_name = competitors[0])
        result2 = generate(prompt, model_name = competitors[1])
        result3 = generate(prompt, model_name = competitors[2])
        pred1 = parse_result(result)
        pred2 = parse_result(result2)
        pred3 = parse_result(result3)

        acc1 = sum(1 for a,b in zip(answer, pred1) if a == b) / len(answer) if pred1 else 0
        acc2 = sum(1 for a,b in zip(answer, pred2) if a == b) / len(answer) if pred2 else 0
        acc3 = sum(1 for a,b in zip(answer, pred3) if a == b) / len(answer) if pred3 else 0

        scores[competitors[0]].append(acc1)
        scores[competitors[1]].append(acc2)
        scores[competitors[2]].append(acc3)
        pbar.update(count)
        # time.sleep(30)
        
        # print(n1s, n2s)

for model in competitors:
    print(f"{model} accuracy: {sum(scores[model])/len(scores[model]):.2%}")