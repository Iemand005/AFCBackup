#!/usr/bin/env python3
"""Log AFC filesystem metadata for DCIM, optionally copy files and restore mtime."""
import json, os, sys, argparse
from datetime import datetime, timezone
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.afc import AfcService

def ns_to_iso(ns):
    secs, rem = divmod(int(ns), 1_000_000_000)
    return datetime.fromtimestamp(secs, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{rem:09d}Z"

def walk(afc, path):
    for name in afc.listdir(path):
        if name in (".", ".."):
            continue
        full = f"{path}/{name}"
        info = afc.get_file_info(full)
        if info.get("st_ifmt") == "S_IFDIR":
            yield from walk(afc, full)
        else:
            yield full, info

ap = argparse.ArgumentParser()
ap.add_argument("-o", "--out", default="iphone_dcim_metadata.jsonl")
ap.add_argument("--copy-to", help="also download files here and restore mtime")
args = ap.parse_args()

afc = AfcService(create_using_usbmux())

with open(args.out, "w") as log:
    for path, info in walk(afc, "DCIM"):
        rec = {"path": path, "afc_raw": info}
        for k in ("st_mtime", "st_birthtime"):
            if k in info:
                rec[k + "_iso"] = ns_to_iso(info[k])
        log.write(json.dumps(rec) + "\n")
        print(path, file=sys.stderr)

        if args.copy_to:
            dest = os.path.join(args.copy_to, path)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as out:
                out.write(afc.get_file_contents(path))
            mt = int(info["st_mtime"])            # nanoseconds
            os.utime(dest, ns=(mt, mt))           # restores mtime exactly