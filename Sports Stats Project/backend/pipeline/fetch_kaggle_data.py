# the goal of this file is to fetch the latest versions of the Kaggle datasets we use
#  we save the versions in a local JSON file, so we can check if the database is already up to date via a simple comparison

# Imports
import sys
import os

# expanding scope of current directory to find files
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import json
from urllib.parse import quote
from pipeline.utils import DATA_DIR


# extracting the JSON file that tracks the last downloaded version of each dataset
tracker = os.path.join(os.path.dirname(__file__), "..", "kaggle_version.json")

# helper function to read the JSON file, extracting the latest download versions
def read_versions():
    # confirming JSON exists, otherwise return empty dict
    if os.path.exists(tracker):
        with open(tracker, "r") as f:
            return json.load(f)
    else:
        return {}

# function that fetches the latest version of a Kaggle dataset, downloads it if it's new, and returns the version number (or None if it's already up to date)
def fetch_kaggle_data(dataset_ref, version_key, file_name=None):
    # calling import in the function so that the script can be run without needing a Kaggle token 
    import kaggle
    print("Authenticating kaggle api...")
    kaggle.api.authenticate()

    # extracting all datasets that match the ref given via the parameter
    datasets = kaggle.api.dataset_list(search=dataset_ref.split("/")[1])

    # extracting the first matching dataset
    dataset = next((d for d in datasets if d.ref == dataset_ref), None)
    if dataset is None:
        raise ValueError(f"Couldn't find the Kaggle dataset '{dataset_ref}'. Check that the name is spelled correctly and the dataset still exists on kaggle.com.")

    # extracting the most recent version of the dataset
    current_version = dataset.current_version_number

    # extracting the last downloaded version from the JSON
    versions = read_versions()
    stored_value = versions.get(version_key)

    # if most recent downloaded version on file matches the most recent version via kaggle, we are up to date
    if (current_version == stored_value):
        print("Dataset " + dataset_ref + " is up to date!")
        return None

    # now we are in the case where we are not up to date, so we must download the newest versions
    if file_name:
        # downloading a specific file if specified via paramter
        kaggle.api.dataset_download_file(dataset.ref, file_name, path=DATA_DIR, unzip=True)

        #  fix for URL-encoded file names
        downloaded_path = os.path.join(DATA_DIR, quote(file_name))

        # checking if downloaded file name matches file name from parameter
        if quote(file_name) != file_name and os.path.exists(downloaded_path):
            # change the name of the file
            os.replace(downloaded_path, os.path.join(DATA_DIR, file_name))
    else:
        # in this case, we are downloading an entire dataset
        kaggle.api.dataset_download_files(dataset.ref, path=DATA_DIR, unzip=True)
    
    return current_version

# function that saves the latest downloaded version for our JSON
# NOTE: this function is called after the data has been successfully loaded into the database, so we don't mark a version as downloaded if the database update failed
def save_kaggle_version(version_key, version):
    # reading the current JSON file, updating the version for the given key, and writing it back to disk
    versions = read_versions()
    versions[version_key] = version

    with open(tracker, "w") as f:
        json.dump(versions, f)
