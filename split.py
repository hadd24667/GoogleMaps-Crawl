import json

input_file = "danang_food_places_raw.jsonl"
output_file = "crawl_danang_food_places.jsonl"

objects = []
buffer = ""
brace = 0

with open(input_file, "r", encoding="utf-8") as f:
    data = f.read()

for ch in data:
    if ch == "{":
        brace += 1
    if brace > 0:
        buffer += ch
    if ch == "}":
        brace -= 1
        if brace == 0:
            try:
                obj = json.loads(buffer)
                objects.append(obj)
            except:
                print("Skip invalid JSON")
            buffer = ""

print("Parsed objects:", len(objects))

with open(output_file, "w", encoding="utf-8") as f:
    for obj in objects:
        json.dump(obj, f, ensure_ascii=False)
        f.write("\n")

print("Saved to:", output_file)