import random
import xml.etree.ElementTree as ET
import argparse

def convert_trip_type(input_file, output_file, target_type="emergency"):
    tree = ET.parse(input_file)
    root = tree.getroot()
    
    candidates = root.findall("vehicle") + root.findall("trip")
    total = len(candidates)
    if total == 0:
        return
    
    count = 0
    # buf = random.randint(300, 500)
    # buf = random.randint(450, 500)
    # buf = 30
    buf = random.randint(250, 300)
    for i, elem in enumerate(candidates):
        if i == buf:
            count += 1
            elem.set("type", target_type)
            # buf += random.randint(450, 500)
            buf += random.randint(400, 450)
        else:
            elem.set("type", "car")

    tree.write(output_file, encoding="utf-8")
    print(f"Converted {count} elements to type '{target_type}' in {output_file}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="map_zhubei_small/routes.rou.xml", help="routes.rou.xml")
    parser.add_argument("--output", default="map_zhubei_small/test.rou.xml", help="output file name")

    args = parser.parse_args()
    convert_trip_type(args.input, args.output)
