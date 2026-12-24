"""One-shot demo: generate data, run the triage workflow, write figures and n8n export."""
from triage.cli import generate, main

if __name__ == "__main__":
    generate()
    main(["demo"])
