import argparse
from pathlib import Path
from typing import Literal
import random
import time
import json
import tranco

from custom_command import LinkCountingCommand
from openwpm.command_sequence import CommandSequence
from openwpm.commands.browser_commands import GetCommand, ScrollToBottom
from openwpm.config import BrowserParams, ManagerParamsInternal
from openwpm.storage.local_storage import LocalArrowProvider
from openwpm.task_manager import TaskManager
from openwpm.storage.leveldb import LevelDbProvider

start_time = time.time()

parser = argparse.ArgumentParser()
parser.add_argument('--tranco', type=int, help="500_batch number", default=1)
args = parser.parse_args()

LIST_ID = "3Q38L" # 04 October 2025

def get_random_batch(items, i, group_size=100, batch_size=500, seed=None):
    if seed is not None:
        random.seed(seed)

    n = len(items)
    groups = n // group_size  # 10,000 groups for 1M items

    selected = [
        random.choice(items[j * group_size:(j + 1) * group_size])
        for j in range(groups)
    ]

    start = (i - 1) * batch_size
    end = i * batch_size
    return selected[start:end]

# Load the latest tranco list. See https://tranco-list.eu/
print("Loading tranco top sites list...")
t = tranco.Tranco(cache=True, cache_dir=".tranco")
latest_list = t.list(list_id=LIST_ID)
top_1m_list = latest_list.top()

batch_1k = get_random_batch(top_1m_list, args.tranco, group_size=100, batch_size=500, seed=2025)

print(f"Batch {args.tranco} size:", len(batch_1k))
batch_file = Path(f"batch_{args.tranco}_sites.json")
with open(batch_file, 'w') as f:
    json.dump(batch_1k, f, indent=2)

sites = ["http://" + x for x in batch_1k]

display_mode: Literal["native", "headless", "xvfb"] = "xvfb"

# Loads the default ManagerParams
# and NUM_BROWSERS copies of the default BrowserParams
NUM_BROWSERS = 2
manager_params = ManagerParamsInternal(num_browsers=NUM_BROWSERS)
browser_params = [BrowserParams(display_mode=display_mode) for _ in range(NUM_BROWSERS)]

# Update browser configuration (use this for per-browser settings)
for browser_param in browser_params:
    # Record HTTP Requests and Responses
    browser_param.http_instrument = True
    # Record cookie changes
    browser_param.cookie_instrument = True
    # Record JS Web API calls
    browser_param.js_instrument = True
    # Set this value as appropriate for the size of your temp directory
    # if you are running out of space
    browser_param.save_content = "script"
    browser_param.maximum_profile_size = 50 * (10**20)  # 50 MB = 50 * 2^20 Bytes

# Update TaskManager configuration (use this for crawl-wide settings)
manager_params.data_directory = Path("./datadir/")
manager_params.log_path = Path("./datadir/openwpm.log")

# memory_watchdog and process_watchdog are useful for large scale cloud crawls.
# Please refer to docs/Configuration.md#platform-configuration-options for more information
# manager_params.memory_watchdog = True
# manager_params.process_watchdog = True


# Commands time out by default after 60 seconds
with TaskManager(
    manager_params,
    browser_params,
    LocalArrowProvider(Path("./datadir/localstorage/")),
    LevelDbProvider(Path("./datadir/leveldb/"))
) as manager:
    # Visits the sites
    for index, site in enumerate(sites):

        def callback(success: bool, val: str = site) -> None:
            print(
                f"CommandSequence for {val} ran {'successfully' if success else 'unsuccessfully'}"
            )

        # Parallelize sites over all number of browsers set above.
        command_sequence = CommandSequence(
            site,
            reset=True,
            site_rank=index,
            callback=callback,
        )

        # Start by visiting the page
        command_sequence.append_command(GetCommand(url=site, sleep=5), timeout=60)
        # Run commands across all browsers (simple parallelization)
        command_sequence.append_command(ScrollToBottom())
        manager.execute_command_sequence(command_sequence)

end_time = time.time()
execution_time = end_time - start_time
print(f"\nTotal execution time: {execution_time / 60:.2f} minutes")