import os
import stat
import hashlib
import re
from typing import Tuple, Dict, Any, Callable, List, Set
from datetime import date, datetime, timedelta

import utils
import navigation


def count_files(path: str) -> Tuple[bool, int]:
    """Recursive file count in the Windows directory."""

    success, items = navigation.list_directory(path)

    if not success:
        return False, 0

    total = 0

    for item in items:
        item_path = os.path.join(path, item["name"])

        if os.path.islink(item_path):
            continue

        if item["type"] == "file":
            total += 1

        elif item["type"] == "directory":
            if os.path.isjunction(item_path):
                continue

            success, subfolder_count = count_files(item_path)

            if not success:
                return False, 0

            total += subfolder_count

    return True, total


def count_bytes(path: str) -> Tuple[bool, int]:
    """Recursive calculation of the total file size in bytes."""

    success, items = navigation.list_directory(path)

    if not success:
        return False, 0

    total_bytes = 0

    for item in items:
        item_path = os.path.join(path, item["name"])

        if os.path.islink(item_path):
            continue

        if item["type"] == "file":
            total_bytes += item["size"]

        elif item["type"] == "directory":
            if os.path.isjunction(item_path):
                continue

            success, subfolder_bytes = count_bytes(item_path)

            if not success:
                return False, 0

            total_bytes += subfolder_bytes

    return True, total_bytes


def analyze_windows_file_types(
        path: str) -> Tuple[bool, Dict[str, Dict[str, Any]]]:
    """Analysis of file types by extensions in Windows."""

    success, items = navigation.list_directory(path)

    if not success:
        return False, {}

    statistics = {}

    for item in items:
        item_path = os.path.join(path, item["name"])

        if os.path.islink(item_path):
            continue

        if item["type"] == "file":
            name = item["name"]
            size = item["size"]

            extension = os.path.splitext(name)[1].lower()

            if not extension:
                extension = "[без расширения]"

            if extension not in statistics:
                statistics[extension] = {
                    "count": 0,
                    "size": 0
                }

            statistics[extension]["count"] += 1
            statistics[extension]["size"] += size

        elif item["type"] == "directory":
            if os.path.isjunction(item_path):
                continue

            success, subfolder_stats = analyze_windows_file_types(item_path)

            if not success:
                return False, {}

            for extension, data in subfolder_stats.items():
                if extension not in statistics:
                    statistics[extension] = {
                        "count": 0,
                        "size": 0
                    }

                statistics[extension]["count"] += data["count"]
                statistics[extension]["size"] += data["size"]

    return True, statistics


def get_windows_file_attributes_stats(path: str) -> Dict[str, int]:
    """Statistics of Windows file attributes."""

    statistics = {
        "hidden": 0,
        "system": 0,
        "readonly": 0
    }

    success, items = navigation.list_directory(path)

    if not success:
        return statistics

    for item in items:
        item_path = os.path.join(path, item["name"])

        if os.path.islink(item_path):
            continue

        if item["type"] == "file":
            try:
                file_info = os.stat(item_path, follow_symlinks=False)
                attributes = file_info.st_file_attributes

                if attributes & stat.FILE_ATTRIBUTE_HIDDEN:
                    statistics["hidden"] += 1

                if attributes & stat.FILE_ATTRIBUTE_SYSTEM:
                    statistics["system"] += 1

                if attributes & stat.FILE_ATTRIBUTE_READONLY:
                    statistics["readonly"] += 1

            except (OSError, AttributeError):
                continue

        elif item["type"] == "directory":
            if os.path.isjunction(item_path):
                continue

            subfolder_stats = get_windows_file_attributes_stats(item_path)

            for attribute in statistics:
                statistics[attribute] += subfolder_stats[attribute]

    return statistics


def show_windows_directory_stats(path: str) -> bool:
    """Output of the Windows Catalyst statistics."""

    success, file_count = count_files(path)
    if not success:
        print("Ошибка при подсчёте файлов.")
        return False

    success, total_bytes = count_bytes(path)
    if not success:
        print("Ошибка при подсчёте размера.")
        return False

    success, file_types = analyze_windows_file_types(path)
    if not success:
        print("Ошибка при анализе расширений.")
        return False

    attributes = get_windows_file_attributes_stats(path)

    directory_count = 0
    largest_files = []
    visited = set()

    def collect_info(current_path: str) -> bool:
        nonlocal directory_count

        real_path = os.path.normcase(
            os.path.realpath(current_path)
        )

        if real_path in visited:
            return True

        visited.add(real_path)

        directory_success, items = navigation.list_directory(current_path)
        if not directory_success:
            return False

        for item in items:
            item_path = os.path.join(
                current_path, item["name"]
            )

            if os.path.islink(item_path):
                continue

            if item["type"] == "file":
                largest_files.append(
                    (item_path, item["size"])
                )

            elif item["type"] == "directory":
                if os.path.isjunction(item_path):
                    continue

                directory_count += 1

                if not collect_info(item_path):
                    return False

        return True

    if not collect_info(path):
        print("Ошибка при обходе каталогов.")
        return False

    largest_files.sort(
        key=lambda file: file[1],
        reverse=True
    )

    print("\nСТАТИСТИКА КАТАЛОГА WINDOWS")
    print("-" * 50)
    print(f"Путь: {path}")
    print(f"Количество файлов: {file_count}")
    print(f"Количество папок: {directory_count}")
    print(f"Общий размер: {utils.format_size(total_bytes)}")

    print("\nСТАТИСТИКА ПО РАСШИРЕНИЯМ")
    for extension, data in sorted(file_types.items()):
        size_text = utils.format_size(data["size"])
        print(f"{extension}: {data['count']} шт., {size_text}")

    print("\nАТРИБУТЫ ФАЙЛОВ")
    for attribute, count in attributes.items():
        print(f"{attribute}: {count}")

    print("\nКРУПНЕЙШИЕ ФАЙЛЫ")
    for file_path, size in largest_files[:5]:
        print(f"{file_path}: {utils.format_size(size)}")

    print("-" * 50)

    return True


def find_duplicate_files_recursive(
    path: str,
    checksum_func: Callable = None,
    visited: Set[str] = None
) -> Dict[str, List[str]]:
    """Recursive search for duplicate files."""

    if visited is None:
        visited = set()

    if checksum_func is None:
        def checksum_func(file_path):
            hasher = hashlib.sha256()

            with open(file_path, "rb") as file:
                for chunk in iter(lambda: file.read(65536), b""):
                    hasher.update(chunk)

            return hasher.hexdigest()

    hashes = {}

    def scan_directory(current_path):
        real_path = os.path.normcase(os.path.realpath(current_path))

        if real_path in visited:
            return

        visited.add(real_path)

        success, items = navigation.list_directory(current_path)

        if not success:
            return

        for item in items:
            item_path = os.path.join(
                current_path, item["name"]
            )

            if os.path.islink(item_path):
                continue

            if item["type"] == "file":
                try:
                    file_hash = checksum_func(item_path)
                except OSError:
                    continue

                if file_hash not in hashes:
                    hashes[file_hash] = []

                hashes[file_hash].append(item_path)

            elif item["type"] == "directory":
                if os.path.isjunction(item_path):
                    continue

                scan_directory(item_path)

    scan_directory(path)

    return {
        file_hash: file_paths
        for file_hash, file_paths in hashes.items()
        if len(file_paths) > 1
    }


def analyze_file_dependencies_recursive(
    root_path: str,
    target_extensions: List[str] = None,
    dependency_tree: Dict[str, List[str]] = None
) -> Dict[str, Any]:
    """Recursive search for dependencies between C/C++ files,
    building dependency graphs and detecting cycles."""

    if target_extensions is None:
        target_extensions = [
            ".c", ".cc", ".cpp", ".cxx",
            ".h", ".hh", ".hpp", ".hxx"
        ]

    extensions = {ext.lower() for ext in target_extensions}
    graph = {
        path: list(dependencies)
        for path, dependencies in (dependency_tree or {}).items()
    }
    visited = set()
    errors = []
    include_pattern = re.compile(r'^\s*#\s*include\s*"([^"]+)"')
    root_path = os.path.abspath(root_path)

    def scan_folder(folder):
        real_folder = os.path.normcase(os.path.realpath(folder))
        if real_folder in visited:
            return
        visited.add(real_folder)

        success, items = navigation.list_directory(folder)
        if not success:
            errors.append(f"Не удалось прочитать папку: {folder}")
            return

        for item in items:
            item_path = os.path.join(folder, item["name"])
            if os.path.islink(item_path):
                continue

            if item["type"] == "directory":
                if os.path.isjunction(item_path):
                    continue
                scan_folder(item_path)
                continue

            if item["type"] != "file":
                continue
            if os.path.splitext(item_path)[1].lower() not in extensions:
                continue

            graph.setdefault(item_path, [])
            try:
                with open(item_path, "r", encoding="utf-8") as source:
                    for line in source:
                        match = include_pattern.match(line)
                        if match is None:
                            continue
                        included = match.group(1).replace("/", os.sep)
                        candidates = [
                            os.path.join(os.path.dirname(item_path), included),
                            os.path.join(root_path, included)
                        ]
                        for candidate in candidates:
                            candidate = os.path.abspath(candidate)
                            if os.path.isfile(candidate):
                                if candidate not in graph[item_path]:
                                    graph[item_path].append(candidate)
                                break
            except (OSError, UnicodeError) as error:
                errors.append(f"Не удалось прочитать файл {item_path}: {error}")

    scan_folder(root_path)

    state = {}
    stack = []
    cycles = []

    def check_cycles(current_file):
        state[current_file] = 1
        stack.append(current_file)
        for dependency in graph.get(current_file, []):
            if state.get(dependency, 0) == 0:
                check_cycles(dependency)
            elif state[dependency] == 1:
                start = stack.index(dependency)
                cycle = stack[start:] + [dependency]
                if cycle not in cycles:
                    cycles.append(cycle)
        stack.pop()
        state[current_file] = 2

    for file_path in graph:
        if state.get(file_path, 0) == 0:
            check_cycles(file_path)

    return {
        "dependencies": graph,
        "cycles": cycles,
        "files_scanned": len(graph),
        "errors": errors
    }


def predict_storage_growth_recursive(
    path: str,
    days_back: int = 30,
    growth_data: Dict[str, List] = None
) -> Dict[str, float]:
    """Estimate storage growth using file modification dates."""

    if days_back < 2:
        raise ValueError("days_back must be at least 2")

    root = os.path.abspath(path)
    if not os.path.isdir(root):
        raise ValueError("The specified path is not a directory")

    today = date.today()
    start = today - timedelta(days=days_back - 1)
    visited = set()
    files = []

    def scan_folder(folder: str, depth: int = 0) -> None:
        if depth > 30:
            return

        real_path = os.path.normcase(os.path.realpath(folder))
        if real_path in visited:
            return
        visited.add(real_path)

        success, items = navigation.list_directory(folder)
        if not success:
            if depth == 0:
                raise OSError("Cannot read the starting directory")
            return

        for item in items:
            item_path = os.path.join(folder, item["name"])
            if os.path.islink(item_path):
                continue

            if item["type"] == "directory":
                if os.path.isjunction(item_path):
                    continue
                scan_folder(item_path, depth + 1)

            elif item["type"] == "file":
                try:
                    info = os.stat(item_path, follow_symlinks=False)
                    modified = date.fromtimestamp(info.st_mtime)
                    files.append((modified, info.st_size))
                except (OSError, ValueError, OverflowError):
                    continue

    scan_folder(root)
    current_bytes = sum(size for _, size in files)
    current_mb = current_bytes / (1024 ** 2)

    history = None
    if growth_data is not None:
        history = growth_data.get(root)

    points = []
    if history:
        for day_value, size_bytes in history:
            if isinstance(day_value, datetime):
                day_value = day_value.date()
            elif isinstance(day_value, str):
                day_value = date.fromisoformat(day_value)
            if isinstance(day_value, date):
                points.append((day_value, float(size_bytes)))
    else:
        for offset in range(days_back):
            day = start + timedelta(days=offset)
            total = sum(
                size for modified, size in files if modified <= day
            )
            points.append((day, float(total)))

    points = sorted(
        (day, size) for day, size in points
        if start <= day <= today
    )

    if len(points) < 2:
        growth_rate = 0.0
    else:
        origin = points[0][0]
        xs = [(day - origin).days for day, _ in points]
        ys = [size for _, size in points]
        mean_x = sum(xs) / len(xs)
        mean_y = sum(ys) / len(ys)

        numerator = sum(
            (x - mean_x) * (y - mean_y)
            for x, y in zip(xs, ys)
        )
        denominator = sum((x - mean_x) ** 2 for x in xs)

        growth_rate = (
            numerator / denominator if denominator else 0.0
        )

    mb = 1024 ** 2
    rate_mb = growth_rate / mb
    predicted_mb = max(0.0, current_mb + rate_mb * days_back)

    return {
        "current_size_mb": round(current_mb, 2),
        "growth_rate_mb_per_day": round(rate_mb, 4),
        "predicted_size_mb": round(predicted_mb, 2),
        "predicted_growth_mb": round(
            predicted_mb - current_mb, 2
        ),
    }