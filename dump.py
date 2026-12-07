#!/usr/bin/env python3
"""Log AFC filesystem metadata for DCIM, optionally copy files and restore mtime."""
import asyncio, inspect, json, os, sys, argparse
from datetime import datetime, timezone
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.afc import AfcService


async def call(fn, *a, **kw):
    r = fn(*a, **kw)
    return await r if inspect.isawaitable(r) else r


def to_dt(v):
    """Accept datetime or raw ns number, return aware UTC datetime."""
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc)   # naive values are treated as local time
    return datetime.fromtimestamp(int(v) / 1e9, tz=timezone.utc)


def clean(info):
    """Make the stat dict JSON-safe."""
    out = {}
    for k, v in info.items():
        out[k] = to_dt(v).isoformat(timespec="microseconds") if isinstance(v, datetime) else v
    return out


async def walk(afc, path):
    for name in await call(afc.listdir, path):
        if name in (".", ".."):
            continue
        full = f"{path}/{name}"
        info = await call(afc.stat, full)
        if info.get("st_ifmt") == "S_IFDIR":
            async for item in walk(afc, full):
                yield item
        else:
            yield full, info


async def read_file(afc, path):
    for name in ("get_file_contents", "read", "pull_bytes"):
        if hasattr(afc, name):
            return await call(getattr(afc, name), path)
    raise RuntimeError("No read method found; run dir(AfcService)")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", default="iphone_dcim_metadata.jsonl")
    ap.add_argument("--copy-to", help="also download files here and restore mtime")
    args = ap.parse_args()

    lockdown = await call(create_using_usbmux)
    afc = AfcService(lockdown)

    with open(args.out, "w") as log:
        async for path, info in walk(afc, "DCIM"):
            rec = {"path": path, "afc": clean(info)}
            log.write(json.dumps(rec) + "\n")
            print(path, file=sys.stderr)

            if args.copy_to:
                dest = os.path.join(args.copy_to, path)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                data = await read_file(afc, path)
                with open(dest, "wb") as out:
                    out.write(data)
                mt = to_dt(info["st_mtime"])
                ns = int(mt.timestamp() * 1e6) * 1000   # microsecond precision
                os.utime(dest, ns=(ns, ns))


asyncio.run(main())