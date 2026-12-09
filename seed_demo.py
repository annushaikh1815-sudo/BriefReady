"""Loads the golden demo project (G1) into the database.  Usage: python seed_demo.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db, workflow as wf
from extract import analyze, load_samples
db.init()
wf.delete_all(demo_only=True)
text = load_samples()["samples"][0]["text"]
pid = wf.create_project(text, analyze(text, use_ai=False), True, 0)
print(f"Demo project #{pid} loaded. Run  python app.py  and open http://127.0.0.1:5000/#p={pid}")
