import gzip
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict

TEMPLATE_FILE = "Uros.xml.gz"
OUTPUT_FILE = "Uros_test.xml.gz"

SOURCE_URLS = [
    "https://iptv-epg.org/files/epg-yerukhmxxn.xml",
    "https://epgshare01.online/epgshare01/epg_ripper_RS1.xml.gz",
    "https://www.open-epg.com/files/serbia1.xml.gz",
    "https://www.open-epg.com/files/serbia2.xml.gz",
    "https://www.open-epg.com/files/serbia4.xml.gz",
    "https://www.open-epg.com/files/serbia5.xml.gz",
    "https://epg.serbianforum.org/losmij/epg.xml.gz",
    "https://www.open-epg.com/files/croatia.xml.gz",
    "https://www.open-epg.com/files/bosnia.xml.gz",
]

# Add ID translations here only when needed.
ID_MAP = {
    # "SOURCE_ID": "YOUR_EXISTING_ID",
}

DOWNLOAD_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 5


def read_xml(data):
    # Detect gzip by its file signature, not its URL extension.
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return ET.fromstring(data)


def download_source(url):
    """Download and parse a source, retrying temporary network/server errors."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    last_error = None
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            # Parse inside the retry block so invalid responses are not accepted.
            return read_xml(data)

        except urllib.error.HTTPError as error:
            last_error = error
            # A 404/410 means the feed is gone. Retrying will not help.
            if error.code in (404, 410):
                raise
        except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError, EOFError) as error:
            last_error = error

        if attempt < DOWNLOAD_ATTEMPTS:
            print(
                f"Attempt {attempt}/{DOWNLOAD_ATTEMPTS} failed: {last_error}. "
                f"Retrying in {RETRY_DELAY_SECONDS}s..."
            )
            time.sleep(RETRY_DELAY_SECONDS)

    raise last_error


# Load the existing published EPG. It remains untouched by this script.
with gzip.open(TEMPLATE_FILE, "rb") as f:
    root = ET.parse(f).getroot()

# Preserve the original channel definitions.
channels = {
    channel.get("id")
    for channel in root.findall("channel")
    if channel.get("id")
}

if not channels:
    raise RuntimeError("The template contains no channel definitions.")

print(f"Original channels: {len(channels)}")

# Collect existing programmes.
programmes = {}
for prog in root.findall("programme"):
    key = (
        prog.get("channel"),
        prog.get("start"),
        prog.get("stop"),
    )
    programmes[key] = prog

# Download fresh programmes. Individual feeds are optional because providers
# sometimes remove or temporarily disable source URLs.
downloaded = 0
matched = 0
unmatched_ids = defaultdict(int)
successful_sources = 0
failed_sources = []

for url in SOURCE_URLS:
    print(f"\nDownloading: {url}")

    try:
        source_root = download_source(url)
    except Exception as error:
        print(f"WARNING: Skipping unavailable source: {error}")
        failed_sources.append((url, str(error)))
        continue

    successful_sources += 1
    source_programmes = source_root.findall("programme")
    print(f"Source processed successfully. Programmes: {len(source_programmes)}")

    for prog in source_programmes:
        source_id = prog.get("channel")
        target_id = ID_MAP.get(source_id, source_id)
        downloaded += 1

        if target_id not in channels:
            unmatched_ids[source_id] += 1
            continue

        prog.set("channel", target_id)
        key = (
            target_id,
            prog.get("start"),
            prog.get("stop"),
        )

        # Fresh data replaces an existing entry with the same
        # channel, start time and stop time.
        programmes[key] = prog
        matched += 1

if successful_sources == 0:
    raise RuntimeError(
        "No EPG sources were downloaded. Original EPG remains untouched."
    )

# Rebuild the XML using the original channel definitions.
new_root = ET.Element(root.tag, root.attrib)
for channel in root.findall("channel"):
    new_root.append(channel)

for prog in programmes.values():
    new_root.append(prog)

# Save as a separate compressed test file. The workflow copies this over
# Uros.xml.gz only after the script succeeds.
tree = ET.ElementTree(new_root)
with gzip.open(OUTPUT_FILE, "wb") as f:
    tree.write(
        f,
        encoding="utf-8",
        xml_declaration=True
    )

print("\nUPDATE SUMMARY")
print(f"Preserved channels: {len(channels)}")
print(f"Successful sources: {successful_sources}/{len(SOURCE_URLS)}")
print(f"Skipped sources: {len(failed_sources)}")
print(f"Downloaded programmes: {downloaded}")
print(f"Matched programmes: {matched}")
print(f"Unmatched channel IDs: {len(unmatched_ids)}")
print(f"Total programmes in test: {len(programmes)}")
print(f"Test output: {OUTPUT_FILE}")

if failed_sources:
    print("\nUnavailable sources:")
    for url, error in failed_sources:
        print(f"- {url}: {error}")

if unmatched_ids:
    print("\nSome source channel IDs did not match:")
    for channel_id, count in list(unmatched_ids.items()):
        print(f"{channel_id}: {count}")
