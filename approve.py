#!/usr/bin/env python3
"""
Run this ON THE SERVER, in a terminal, whenever Claude says a command is
waiting for approval:

    cd mcp-admin && source venv/bin/activate && python approve.py

Lists every pending Tier-2 command and lets you approve or deny each one by
hand. Nothing executes here -- approving just flips a status flag; Claude
still has to call execute_command (and you'll typically confirm with it in
chat first) before anything actually runs.
"""
import db

def main():
    db.init()
    pending = db.list_pending()
    if not pending:
        print("No pending commands.")
        return
    for row in pending:
        print("\n" + "=" * 60)
        print(f"Request #{row['id']}  (requested {row['requested_at']})")
        print(f"Reason:  {row['reason']}")
        print(f"Command: {row['command']}")
        ans = input("Approve this? [y/N/q to stop]: ").strip().lower()
        if ans == "q":
            break
        if ans == "y":
            db.set_status(row["id"], "approved", decided_at=db.now())
            print(f"-> #{row['id']} approved.")
        else:
            db.set_status(row["id"], "denied", decided_at=db.now())
            print(f"-> #{row['id']} denied.")

if __name__ == "__main__":
    main()
