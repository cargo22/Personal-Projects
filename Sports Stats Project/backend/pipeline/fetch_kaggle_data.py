import sys
import os

# expanding scope of current directory to find files
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import kaggle
import json
from urllib.parse import quote
from pipeline.utils import DATA_DIR

tracker = os.path.join(os.path.dirname(__file__), "..", "kaggle_version.json")

def fetch_kaggle_data(dataset_ref, version_key, file_name=None):
    print("Authenticating kaggle api...")
    kaggle.api.authenticate()

    datasets = kaggle.api.dataset_list(search=dataset_ref.split("/")[1])
    match = [dataset for dataset in datasets if dataset.ref == dataset_ref][0]

    current_version = match.current_version_number

    if (os.path.exists(tracker)):
        with open(tracker, "r") as f:
            saved_data = json.load(f)
        stored_value = saved_data[version_key] if version_key in saved_data else None
    else:
        stored_value = None
    
    if (current_version == stored_value):
        print("Dataset " + dataset_ref + " is up to date!")
        return None

    # download the new CSVs, but DON'T save the version yet —
    # we only save it once the database load fully succeeds (see save_kaggle_version)
    if file_name:
        kaggle.api.dataset_download_file(match.ref, file_name, path=DATA_DIR, unzip=True)

        # Kaggle saves single-file downloads under their URL-encoded name
        # (ie: "Player Award Shares.csv" -> "Player%20Award%20Shares.csv"), so we rename it back.
        # only when the names differ and the encoded file is actually there — if a future version
        # of the Kaggle library fixes this, the file already has the right name and there's nothing to do
        downloaded_path = os.path.join(DATA_DIR, quote(file_name))
        if quote(file_name) != file_name and os.path.exists(downloaded_path):
            os.replace(downloaded_path, os.path.join(DATA_DIR, file_name))
    else:
        kaggle.api.dataset_download_files(match.ref, path=DATA_DIR, unzip=True)
    
    return current_version

# called only after load_all() finishes without crashing.
# if the load crashes, this never runs, so the next run sees the old version and retries.
def save_kaggle_version(version_key, version):
    # start empty — on a fresh machine there's no tracker file yet, so there's nothing to read
    versions = {}

    # if the file exists, load every saved version so we don't erase the other dataset's entry
    if os.path.exists(tracker):
        with open(tracker, "r") as f:
            versions = json.load(f)

    versions[version_key] = version

    with open(tracker, "w") as f:
        json.dump(versions, f)
