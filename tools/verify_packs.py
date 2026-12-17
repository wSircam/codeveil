"""Developer tool: checks the JVM library packs against real library sources.

For each JVM pack (codeveil/data/libs) it picks two versions of the
library's main artifact: the latest stable one and the stable one that most
artifacts on Maven depend on directly (deps.dev "directDependentCount", a
proxy for use: Maven Central has no public per-version download counts).
It downloads the sources jars of the library's artifacts for each version
(Maven Central or Google Maven), collects the names those sources declare
and reports, per version, the pack names that the sources do not declare.

A name counts as declared when the sources define it as a class,
interface, object, annotation, enum constant, function, method, property
or field, or define a Java getter or setter that Kotlin exposes as a
property (getLifecycle -> lifecycle).

    python tools/verify_packs.py                  # every JVM pack
    python tools/verify_packs.py retrofit room    # some packs
    python tools/verify_packs.py --json out.json  # also write the report
    python tools/verify_packs.py --check          # check the @verified versions;
                                                  # exit 1 on a missing name

Downloads are cached in ~/.codeveil-dev/maven-cache (outside the
repository). The jars are only read as zip archives of text; nothing in
them is run. This is not part of the shipped package.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from codeveil.languages import libraries  # noqa: E402

CENTRAL = "https://repo1.maven.org/maven2"
GOOGLE = "https://dl.google.com/android/maven2"
DEPS_DEV = "https://api.deps.dev/v3alpha/systems/maven/packages"
CACHE = os.path.join(os.path.expanduser("~"), ".codeveil-dev", "maven-cache")
USER_AGENT = "codeveil-verify-packs"

# Each pack: (repository, "group:artifact") of its main artifact, then the
# companion artifacts whose sources also count. A companion "same" takes
# the main artifact's version; "own" takes its own latest stable version.
# A library whose major versions live under different artifacts (Coil 2
# and Coil 3) has a list of such lines, each checked on its own.
PACKS = {
    "appcompat": ((GOOGLE, "androidx.appcompat:appcompat"), [
        ("own", GOOGLE, "androidx.fragment:fragment"),
    ]),
    "coil": [
        ((CENTRAL, "io.coil-kt:coil"), [
            ("same", CENTRAL, "io.coil-kt:coil-base"),
            ("same", CENTRAL, "io.coil-kt:coil-compose"),
            ("same", CENTRAL, "io.coil-kt:coil-compose-base"),
        ]),
        ((CENTRAL, "io.coil-kt.coil3:coil"), [
            ("same", CENTRAL, "io.coil-kt.coil3:coil-core"),
            ("same", CENTRAL, "io.coil-kt.coil3:coil-compose"),
            ("same", CENTRAL, "io.coil-kt.coil3:coil-compose-core"),
        ]),
    ],
    "dagger": ((CENTRAL, "com.google.dagger:dagger"), [
        ("own", CENTRAL, "javax.inject:javax.inject"),
    ]),
    "datastore": ((GOOGLE, "androidx.datastore:datastore-preferences"), [
        ("same", GOOGLE, "androidx.datastore:datastore-core"),
        ("same", GOOGLE, "androidx.datastore:datastore-preferences-core"),
        ("same", GOOGLE, "androidx.datastore:datastore"),
    ]),
    "gson": ((CENTRAL, "com.google.code.gson:gson"), []),
    "hilt": ((CENTRAL, "com.google.dagger:hilt-android"), [
        ("same", CENTRAL, "com.google.dagger:hilt-core"),
        ("own", GOOGLE, "androidx.hilt:hilt-work"),
        ("own", GOOGLE, "androidx.hilt:hilt-common"),
        ("own", GOOGLE, "androidx.hilt:hilt-navigation-compose"),
        ("own", GOOGLE, "androidx.hilt:hilt-lifecycle-viewmodel-compose"),
    ]),
    "junit4": ((CENTRAL, "junit:junit"), []),
    "kotlinx-serialization": ((CENTRAL, "org.jetbrains.kotlinx:kotlinx-serialization-core"), [
        ("same", CENTRAL, "org.jetbrains.kotlinx:kotlinx-serialization-json"),
    ]),
    "lifecycle": ((GOOGLE, "androidx.lifecycle:lifecycle-runtime-ktx"), [
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-livedata"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-livedata-core"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-livedata-ktx"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-viewmodel"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-viewmodel-ktx"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-viewmodel-savedstate"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-common"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-runtime"),
        ("same", GOOGLE, "androidx.lifecycle:lifecycle-runtime-compose"),
        ("own", GOOGLE, "androidx.activity:activity-ktx"),
        ("own", GOOGLE, "androidx.activity:activity"),
        ("own", GOOGLE, "androidx.fragment:fragment"),
        ("own", GOOGLE, "androidx.fragment:fragment-ktx"),
    ]),
    "mockito-kotlin": ((CENTRAL, "org.mockito.kotlin:mockito-kotlin"), []),
    "navigation": ((GOOGLE, "androidx.navigation:navigation-runtime"), [
        ("same", GOOGLE, "androidx.navigation:navigation-common"),
        ("same", GOOGLE, "androidx.navigation:navigation-runtime-ktx"),
        ("same", GOOGLE, "androidx.navigation:navigation-fragment"),
        ("same", GOOGLE, "androidx.navigation:navigation-fragment-ktx"),
        ("same", GOOGLE, "androidx.navigation:navigation-ui"),
        ("same", GOOGLE, "androidx.navigation:navigation-ui-ktx"),
        ("same", GOOGLE, "androidx.navigation:navigation-compose"),
    ]),
    "okhttp": ((CENTRAL, "com.squareup.okhttp3:okhttp"), [
        ("same", CENTRAL, "com.squareup.okhttp3:logging-interceptor"),
    ]),
    "picasso": ((CENTRAL, "com.squareup.picasso:picasso"), []),
    "realm": ((CENTRAL, "io.realm:realm-android-library"), [
        ("same", CENTRAL, "io.realm:realm-annotations"),
    ]),
    "retrofit": ((CENTRAL, "com.squareup.retrofit2:retrofit"), [
        ("same", CENTRAL, "com.squareup.retrofit2:converter-gson"),
        ("same", CENTRAL, "com.squareup.retrofit2:converter-moshi"),
        ("same", CENTRAL, "com.squareup.retrofit2:converter-scalars"),
    ]),
    "robolectric": ((CENTRAL, "org.robolectric:robolectric"), []),
    "room": ((GOOGLE, "androidx.room:room-runtime"), [
        ("same", GOOGLE, "androidx.room:room-common"),
        ("same", GOOGLE, "androidx.room:room-ktx"),
    ]),
    "rxjava2": ((CENTRAL, "io.reactivex.rxjava2:rxjava"), []),
    "timber": ((CENTRAL, "com.jakewharton.timber:timber"), []),
    "truth": ((CENTRAL, "com.google.truth:truth"), []),
    "workmanager": ((GOOGLE, "androidx.work:work-runtime"), [
        ("same", GOOGLE, "androidx.work:work-runtime-ktx"),
    ]),
}

# Kotlin Multiplatform libraries publish their JVM and Android sources
# under these suffixed artifacts; their sources count too.
PLATFORM_SUFFIXES = ("", "-android", "-jvm")

UNSTABLE_RE = re.compile(r"(alpha|beta|rc|cr|m\d|snapshot|eap|dev|preview)", re.IGNORECASE)
IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
KOTLIN_DECL_RE = re.compile(
    r"\b(?:class|interface|object|typealias|fun(?!\s+interface\b)|val|var)\s+"
    r"(?:<[^>{(]*>\s*)?(?:[\w.<>?*, ]+\.)?(" + IDENT + r")")
# A Kotlin file seen from Java as a class: @file:JvmName("Transformations").
JVM_NAME_RE = re.compile(r"@file:JvmName\(\s*\"(" + IDENT + r")\"")
JAVA_TYPE_RE = re.compile(r"\b(?:class|interface|enum|@interface|record)\s+(" + IDENT + r")")
JAVA_METHOD_RE = re.compile(
    r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*"
    r"(?:(?:public|protected|private|static|final|abstract|default|synchronized|native"
    r"|@[\w.]+(?:\([^)]*\))?)\s+)*"
    r"(?:<[^;{]*?>\s+)?(?:@[\w.]+\s+)?[\w.$<>\[\]?, ]+?\s+(" + IDENT + r")\s*\(")
JAVA_FIELD_RE = re.compile(
    r"^\s*(?:(?:public|protected|static|final|volatile|transient)\s+)+[\w.$<>\[\]?, ]+?\s+("
    + IDENT + r")\s*[=;]")
CONSTANT_RE = re.compile(r"^\s*(?:@\w+\s+)*([A-Z][A-Z0-9_]*)\s*(?:[,;(]|$)")
NOT_A_METHOD = {"return", "new", "throw", "else", "if", "while", "for", "switch", "case", "catch"}


def fetch(url: str) -> bytes | None:
    """GET url; None on 404. Retries other failures a few times."""
    for attempt in range(4):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if attempt == 3:
                raise
        except urllib.error.URLError:
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)
    return None


def cached(name: str, url: str) -> bytes | None:
    """fetch with an on-disk cache; a missing file is cached as empty."""
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        with open(path, "rb") as handle:
            data = handle.read()
        return data or None
    data = fetch(url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data or b"")
    return data


def _path(coordinate: str) -> tuple:
    group, artifact = coordinate.split(":")
    return group.replace(".", "/"), artifact


def stable_versions(repository: str, coordinate: str) -> list:
    """Stable versions of an artifact, oldest first (maven-metadata order)."""
    group, artifact = _path(coordinate)
    data = fetch("%s/%s/%s/maven-metadata.xml" % (repository, group, artifact))
    if not data:
        return []
    root = ElementTree.fromstring(data)
    versions = [node.text for node in root.iter("version") if node.text]
    return [version for version in versions if not UNSTABLE_RE.search(version)]


def _version_key(version: str) -> tuple:
    return tuple(int(part) if part.isdigit() else 0 for part in re.split(r"[.\-]", version))


def latest(versions: list) -> str | None:
    return max(versions, key=_version_key) if versions else None


def direct_dependents(coordinate: str, version: str) -> int:
    """deps.dev count of artifacts that depend directly on this version."""
    name = urllib.parse.quote(coordinate, safe="")
    url = "%s/%s/versions/%s:dependents" % (DEPS_DEV, name, urllib.parse.quote(version, safe=""))
    data = cached("deps-dev/%s/%s.json" % (coordinate.replace(":", "/"), version), url)
    if not data:
        return 0
    return int(json.loads(data).get("directDependentCount", 0))


def most_used(coordinate: str, versions: list) -> tuple:
    """(version, count) with the most direct dependents."""
    best = (None, 0)
    for version in versions:
        count = direct_dependents(coordinate, version)
        if count > best[1]:
            best = (version, count)
    return best


def sources_of(repository: str, coordinate: str, version: str) -> list:
    """Texts of the .java and .kt files of the sources jars of one
    artifact version (with its platform variants)."""
    group, artifact = _path(coordinate)
    texts = []
    for suffix in PLATFORM_SUFFIXES:
        name = artifact + suffix
        url = "%s/%s/%s/%s/%s-%s-sources.jar" % (repository, group, name, version, name, version)
        data = cached("jars/%s/%s/%s-%s-sources.jar" % (group, name, name, version), url)
        if not data:
            continue
        jar = os.path.join(CACHE, "jars", group, name, "%s-%s-sources.jar" % (name, version))
        with zipfile.ZipFile(jar) as archive:
            for entry in archive.namelist():
                if entry.endswith((".java", ".kt")):
                    texts.append((entry, archive.read(entry).decode("utf-8", "replace")))
    return texts


def declared_names(texts) -> set:
    """Names that the sources declare (see the module docstring)."""
    names = set()
    for entry, text in texts:
        if entry.endswith(".kt"):
            names.update(KOTLIN_DECL_RE.findall(text))
            names.update(JVM_NAME_RE.findall(text))
            for line in text.splitlines():
                match = CONSTANT_RE.match(line)
                if match:
                    names.add(match.group(1))
            continue
        names.update(JAVA_TYPE_RE.findall(text))
        for line in text.splitlines():
            for regex in (JAVA_METHOD_RE, JAVA_FIELD_RE, CONSTANT_RE):
                match = regex.match(line)
                if match and match.group(1) not in NOT_A_METHOD:
                    names.add(match.group(1))
    return names


def has(name: str, declared: set) -> bool:
    if name in declared:
        return True
    capital = name[:1].upper() + name[1:]
    # Kotlin property over a Java getter or setter.
    return any(prefix + capital in declared for prefix in ("get", "set", "is")) or (
        name.startswith("is") and "get" + name[2:] in declared)


def lines_of(pack_id: str) -> list:
    """The artifact lines of a pack (see PACKS)."""
    entry = PACKS[pack_id]
    return entry if isinstance(entry, list) else [entry]


def check_pack(pack, line, versions_wanted=None) -> dict:
    """Report for one artifact line of a pack: the versions checked and
    the missing names. versions_wanted: only those of them that the line
    publishes."""
    (repository, coordinate), companions = line
    stable = stable_versions(repository, coordinate)
    newest = latest(stable)
    popular, count = most_used(coordinate, stable)
    if versions_wanted:
        versions = [version for version in versions_wanted if version in stable]
    else:
        versions = sorted({newest, popular} - {None}, key=_version_key)
    own = {}
    for rule, companion_repository, companion in companions:
        if rule == "own":
            own[companion] = latest(stable_versions(companion_repository, companion))
    report = {
        "pack": pack.id,
        "artifact": coordinate,
        "latest": newest,
        "most_used": popular,
        "most_used_dependents": count,
        "companions": own,
        "versions": {},
    }
    for version in versions:
        texts = sources_of(repository, coordinate, version)
        used = [coordinate + ":" + version] if texts else []
        for rule, companion_repository, companion in companions:
            companion_version = own[companion] if rule == "own" else version
            if not companion_version:
                continue
            found = sources_of(companion_repository, companion, companion_version)
            if found:
                used.append(companion + ":" + companion_version)
            texts.extend(found)
        declared = declared_names(texts)
        missing = sorted(name for name in pack.names if not has(name, declared))
        report["versions"][version] = {"artifacts": used, "files": len(texts), "missing": missing}
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("packs", nargs="*", help="pack ids (default: every JVM pack)")
    parser.add_argument("--version", action="append", help="check this version instead")
    parser.add_argument("--json", help="write the report to this file")
    parser.add_argument("--check", action="store_true",
                        help="check the @verified versions of each pack; exit 1 on a missing name")
    args = parser.parse_args(argv)
    failed = False
    packs = {pack.id: pack for pack in libraries.builtin_packs()}
    ids = args.packs or sorted(PACKS)
    reports = []
    for pack_id in ids:
        if pack_id not in PACKS or pack_id not in packs:
            print("%s: not a JVM pack known to this tool" % pack_id, file=sys.stderr)
            continue
        wanted = args.version
        if args.check and not wanted:
            wanted = list(packs[pack_id].verified) or None
        checked = set()
        for line in lines_of(pack_id):
            report = check_pack(packs[pack_id], line, wanted)
            reports.append(report)
            print("%s (%s): latest %s, most used %s (%d direct dependents)" % (
                pack_id, report["artifact"], report["latest"], report["most_used"],
                report["most_used_dependents"]))
            for version, result in report["versions"].items():
                checked.add(version)
                print("  %s: %d files, missing %d: %s" % (
                    version, result["files"], len(result["missing"]),
                    " ".join(result["missing"]) or "-"))
                if version in packs[pack_id].verified and (
                        result["missing"] or not result["files"]):
                    failed = True
        unknown = set(packs[pack_id].verified) - checked
        if args.check and unknown:
            print("  @verified versions not published: %s" % " ".join(sorted(unknown)))
            failed = True
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(reports, handle, indent=2)
    return 1 if args.check and failed else 0


if __name__ == "__main__":
    sys.exit(main())
