#!/usr/bin/env python3

import os
import agents, fastapi, openai
from dotenv import load_dotenv

load_dotenv()
assert os.environ["OPENAI_API_KEY"] and os.environ["OPENAI_MODEL"]

print("OK")
