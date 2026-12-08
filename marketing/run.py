#!/usr/bin/env python3
"""Somen agenttiputken komentorivi.

  python run.py tick              # kaikki kerralla: suunnittele, rakenna, julkaise erääntyneet (ajastetaan 30 min välein)
  python run.py plan [--next]     # tee tämän (tai seuraavan) viikon sisältökalenteri
  python run.py build             # tee kuvat, videot ja tekstit lähiajan postauksille
  python run.py publish           # julkaise erääntyneet postaukset
  python run.py status            # näytä kalenteri ja julkaisut
  python run.py check             # testaa jokaisen alustan tunnukset
  python run.py demo              # koko putki ilman tilejä: kuvat + videot + tekstit kansioon output/
  python run.py tiktok-auth [--code CODE]
  python run.py pause | resume    # hätäjarru
Lisävalinta --offline: ei Claude-kutsuja (pohjiin perustuvat tekstit).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta

from pipeline import planner, runner, state
from pipeline.publishers import PUBLISHERS
from pipeline.publishers import tiktok as tt
from pipeline.settings import DRY_RUN, PAUSE_FILE, TZ


def cmd_status(_):
    print(f"DRY_RUN={'1' if DRY_RUN else '0'}  PAUSED={PAUSE_FILE.exists()}")
    since = state.now_utc() - timedelta(days=7)
    for p in state.posts():
        if p["scheduled_at"] < since:
            continue
        local = p["scheduled_at"].astimezone(TZ).strftime("%a %d.%m. %H:%M")
        print(f"{p['id']}  {local}  {p['status']:<9} {p['plan']['format']:<8} "
              f"{','.join(p['plan']['platforms']):<28} {p['plan']['concept'][:60]}")
    with state._conn() as c:  # noqa: SLF001
        rows = c.execute("SELECT post_id, platform, status, remote_id, error, created_at FROM publications "
                         "ORDER BY id DESC LIMIT 20").fetchall()
    print("\nViimeisimmät julkaisut:")
    for r in rows:
        print(f"  {r['created_at']}  {r['platform']:<9} {r['status']:<9} {r['post_id']}  {r['remote_id'] or ''} {r['error'] or ''}")


def cmd_check(_):
    for name, pub in PUBLISHERS.items():
        if not pub.configured():
            print(f"{name:<10} ✗ tunnukset puuttuvat")
            continue
        try:
            print(f"{name:<10} ✓ {json.dumps(pub.whoami(), ensure_ascii=False)[:300]}")
        except Exception as e:  # noqa: BLE001
            print(f"{name:<10} ✗ {e}")
    if PUBLISHERS["facebook"].configured():
        try:
            info = PUBLISHERS["facebook"].whoami()
            ig = (info.get("instagram_business_account") or {}).get("id")
            if ig:
                print(f"\nVinkki: IG_USER_ID={ig}")
        except Exception:  # noqa: BLE001
            pass


def cmd_demo(args):
    """Rakentaa seuraavien päivien postaukset heti (aikataulusta välittämättä) ja tekee kuivajulkaisun."""
    start = planner.week_start(datetime.now(TZ).date())
    planner.plan_week(start, offline=args.offline)
    from pipeline import assets, llm, writers
    use_llm = llm.available() and not args.offline
    for p in state.posts(week=planner.iso_week(start))[: args.n]:
        a = assets.render_post(p)
        copy = writers.write_post(p, use_llm)
        state.update_post(p["id"], status="ready" if copy else "rejected", assets=a, copy=copy)
        print(f"\n=== {p['id']} [{p['plan']['format']}] {p['plan']['concept']}")
        print(f"    kuvat: {a['feed'][0].rsplit('/', 1)[0]}  video: {a['video'] or '-'}")
        for plat, c in copy.items():
            print(f"--- {plat}:\n{c['text']}")


def cmd_tiktok_auth(args):
    if args.code:
        tt.exchange_code(args.code)
        print("TikTok yhdistetty ✓")
    else:
        print("Avaa tämä linkki, hyväksy, ja kopioi osoiterivin ?code=... arvo:\n" + tt.auth_url())
        print("\nAja sitten: python run.py tiktok-auth --code <koodi>")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("tick", "plan", "build", "publish", "status", "check", "demo", "tiktok-auth", "pause", "resume"):
        sp = sub.add_parser(name)
        sp.add_argument("--offline", action="store_true")
        if name == "plan":
            sp.add_argument("--next", action="store_true")
        if name == "demo":
            sp.add_argument("-n", type=int, default=4)
        if name == "tiktok-auth":
            sp.add_argument("--code")
    args = ap.parse_args()

    if args.cmd == "tick":
        runner.tick(args.offline)
    elif args.cmd == "plan":
        start = planner.week_start(datetime.now(TZ).date()) + timedelta(days=7 if args.next else 0)
        print(f"{planner.plan_week(start, args.offline)} postausta suunniteltu")
    elif args.cmd == "build":
        runner.build_due(args.offline)
    elif args.cmd == "publish":
        runner.publish_due()
    elif args.cmd == "status":
        cmd_status(args)
    elif args.cmd == "check":
        cmd_check(args)
    elif args.cmd == "demo":
        cmd_demo(args)
    elif args.cmd == "tiktok-auth":
        cmd_tiktok_auth(args)
    elif args.cmd == "pause":
        PAUSE_FILE.touch()
        state.log("pause.on", "warn")
    elif args.cmd == "resume":
        PAUSE_FILE.unlink(missing_ok=True)
        state.log("pause.off")


if __name__ == "__main__":
    main()
