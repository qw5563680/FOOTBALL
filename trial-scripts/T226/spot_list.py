import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8")); pick = {1, 4, 9, 13, 24, 29, 30, 32, 35, 38, 39, 45, 48, 50}
for o in j:
    if o["no"] in pick:
        for k, s in enumerate(o["sources"]): print("%d_%d\t%s" % (o["no"], k, s["url"]))
