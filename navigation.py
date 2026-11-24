import os
import stat
import fnmatch
from datetime import datetime
from typing import List, Dict, Any, Tuple, Set, Generator
import utils  # Импорт функций архитектора

"""Stage 1."""


def get_current_drive() -> str:
    """Getting the current Windows drive"""
    # Узнаём, в какой папке сейчас запущена программа
    current_path = os.getcwd()

    # Получаем название диска
    drive, _ = os.path.splitdrive(current_path)

    return drive


def list_available_drives() -> List[str]:
    """Obtaining a list of available Windows drives"""
    # Проверяем, что программа запущена на Windows
    if not utils.is_windows_os():
        return []

    try:
        # Получаем список доступных дисков
        return [drive.rstrip("\\") for drive in os.listdrives()]

    except OSError:
        # Возвращаем пустой список при ошибке
        return []


def list_directory(path: str) -> Tuple[bool, List[Dict[str, Any]]]:
    """Displaying the contents of a directory in Windows"""
    # Получаем содержимое папки
    items = utils.safe_windows_listdir(path)

    # Проверяем, существует ли папка и доступна ли она для чтения
    if not items:
        if not os.path.isdir(path):
            return False, []

        try:
            os.listdir(path)
        except OSError:
            return False, []

    # Создаём список для хранения информации о файлах и папках
    result = []

    try:
        for name in items:
            # Формируем полный путь к элементу
            full_path = os.path.join(path, name)

            try:
                # Получаем информацию о файле или папке
                file_info = os.stat(full_path)

                # Формируем словарь с характеристиками элемента
                item = {
                    'name': name,
                    'type': 'directory' if os.path.isdir(full_path) else 'file',
                    'size': file_info.st_size,
                    'modified': datetime.fromtimestamp(file_info.st_mtime).strftime('%Y-%m-%d'),
                    'hidden': utils.is_hidden_windows_file(full_path)
                }

                result.append(item)

            except OSError:
                continue

        return True, result

    except OSError:
        return False, []


def format_directory_output(items: List[Dict[str, Any]], current_path: str = "") -> None:
    """Formatted output of directory contents for Windows"""

    print("\nСОДЕРЖИМОЕ ПАПКИ")
    print("-" * 75)
    print(f"{'ТИП':<10} {'НАЗВАНИЕ':<25} {'РАЗМЕР':<12} {'ДАТА ИЗМЕНЕНИЯ':<15}")
    print("-" * 75)

    directories = 0
    files = 0

    # Сначала показываем папки, затем файлы
    items = sorted(items, key=lambda item: (
        item.get('type') != 'directory',
        item.get('name', '').lower()
    ))

    for item in items:
        name = item.get('name', 'Неизвестно')
        item_type = item.get('type', 'file')
        size = item.get('size', 0)
        modified = item.get('modified', 'Неизвестно')
        hidden = item.get('hidden', False)

        if item_type == 'directory':
            type_name = '[ПАПКА]'
            size_text = '—'
            directories += 1
        else:
            type_name = '[ФАЙЛ]'
            size_text = utils.format_size(size)
            files += 1

        hidden_text = ' [СКРЫТЫЙ]' if hidden else ''

        print(
            f"{type_name:<10} "
            f"{name:<25} "
            f"{size_text:<12} "
            f"{modified:<15}"
            f"{hidden_text}"
        )

    print("-" * 75)
    print(f"Всего: {directories} папок, {files} файлов")

    # Если находимся в корне диска, показываем доступные диски
    if current_path:
        drive, _ = os.path.splitdrive(current_path)
        drive_root = drive + os.sep

        if os.path.abspath(current_path) == os.path.abspath(drive_root):
            print("\nДОСТУПНЫЕ ДИСКИ:")

            for available_drive in list_available_drives():
                print(f"  {available_drive}")


def move_up(current_path: str) -> str:
    """Navigating to the parent directory in Windows"""

    parent_path = utils.get_parent_path(current_path)

    # Проверяем, находимся ли уже в корне диска
    if os.path.normpath(parent_path) == os.path.normpath(current_path):

        current_drive = os.path.splitdrive(current_path)[0].upper()

        available_drives = [
            drive.upper() for drive in list_available_drives()
        ]

        if len(available_drives) <= 1:
            return current_path

        if current_drive not in available_drives:
            return current_path

        current_index = available_drives.index(current_drive)

        next_index = (current_index + 1) % len(available_drives)

        new_path = available_drives[next_index] + os.sep

    else:
        new_path = parent_path

    is_valid, error = utils.validate_windows_path(new_path)

    if not is_valid:
        return current_path

    return new_path


def move_down(current_path: str, target_dir: str) -> Tuple[bool, str]:
    """Navigating to the specified subdirectory in Windows"""

    items = utils.safe_windows_listdir(current_path)

    # Проверяем, существует ли целевая папка в текущей папке
    if target_dir.casefold() not in [item.casefold() for item in items]:
        return False, current_path

    new_path = os.path.join(current_path, target_dir)

    # Проверяем, что путь существует и является папкой
    if not os.path.isdir(new_path):
        return False, current_path

    # Проверяем корректность пути
    is_valid, error = utils.validate_windows_path(new_path)

    if not is_valid:
        return False, current_path

    # Проверяем доступность содержимого папки
    items = utils.safe_windows_listdir(new_path)

    if not items:
        try:
            os.listdir(new_path)
        except OSError:
            return False, current_path

    return True, new_path


def get_windows_special_folders() -> Dict[str, str]:
    """Obtaining paths to special Windows folders"""

    user_profile = os.environ.get("USERPROFILE")

    if not user_profile:
        return {}

    folders = {
        "Desktop": os.path.join(user_profile, "Desktop"),
        "Documents": os.path.join(user_profile, "Documents"),
        "Downloads": os.path.join(user_profile, "Downloads"),
        "Pictures": os.path.join(user_profile, "Pictures"),
        "Music": os.path.join(user_profile, "Music"),
        "Videos": os.path.join(user_profile, "Videos")
    }

    return {
        name: path
        for name, path in folders.items()
        if os.path.isdir(path)
    }


"""Stage 2."""


def build_windows_tree_recursive(
        path: utils.PathString,
        depth: int = 0,
        max_depth: int = 5,
        visited: Set[str] = None
) -> Dict[str, Any]:

    """Recursive construction of the Windows directory tree with visualization"""

    if visited is None:
        visited = set()

    # Приводим путь к абсолютному виду
    path = os.path.abspath(os.fspath(path))

    # Получаем имя текущего объекта
    name = os.path.basename(os.path.normpath(path))

    if not name:
        name = path

    # Создаём описание текущего объекта
    tree = {
        "name": name,
        "type": "directory",
        "children": []
    }

    # Проверяем существование и доступность папки
    try:
        if not os.path.isdir(path):
            return {
                "name": name,
                "type": "directory",
                "children": [],
                "error": "Путь не является доступной папкой"
            }

        # Получаем информацию о папке
        info = os.stat(path, follow_symlinks=False)

        # Не заходим в символические ссылки и junction
        if stat.S_ISLNK(info.st_mode) or os.path.islink(path) or os.path.isjunction(path):
            return tree

        # Получаем уникальный идентификатор папки
        folder_id = str(info.st_dev) + ":" + str(info.st_ino)

        # Проверяем, не посещали ли мы эту папку раньше
        if folder_id in visited:
            return tree

        visited.add(folder_id)

        # Останавливаем рекурсию при достижении максимальной глубины
        if depth >= max_depth:
            return tree

        # Получаем содержимое папки
        items = os.scandir(path)

        with items:
            for item in items:

                # Пропускаем системные каталоги Windows
                if item.name.lower() in [
                    "system volume information",
                    "$recycle.bin",
                    "config.msi"
                ]:
                    continue

                # Получаем полный путь к элементу
                full_path = os.path.join(path, item.name)

                try:
                    # Проверяем, является ли элемент папкой
                    if item.is_dir(follow_symlinks=False):

                        # Рекурсивно обрабатываем вложенную папку
                        child = build_windows_tree_recursive(
                            full_path,
                            depth + 1,
                            max_depth,
                            visited
                        )

                    else:
                        # Добавляем обычный файл
                        child = {
                            "name": item.name,
                            "type": "file"
                        }

                    tree["children"].append(child)

                except OSError:
                    # Пропускаем элементы, к которым нет доступа
                    continue

        # Сортируем: сначала папки, затем файлы
        tree["children"].sort(
            key=lambda item: (
                item["type"] != "directory",
                item["name"].lower()
            )
        )

    except (OSError, PermissionError, ValueError):
        tree["error"] = "Не удалось прочитать содержимое папки"

    return tree


def recursive_path_explorer(
        start_path: str,
        history: List[str] = None
) -> Generator[Tuple[str, List[str]], None, None]:

    """A recursive generator for navigation with history tracking."""

    # Создаём историю, если она ещё не передана
    if history is None:
        history = []

    # Множество для хранения уже посещённых папок
    visited: Set[str] = set()

    def explore(current_path: str):
        # Приводим путь к абсолютному виду
        current_path = os.path.abspath(current_path)

        # Получаем идентификатор пути для проверки повторных посещений
        path_id = os.path.normcase(os.path.realpath(current_path))

        # Проверяем, не посещали ли мы эту папку раньше
        if path_id in visited:
            return

        # Не обрабатываем символические ссылки и junction
        if os.path.islink(current_path) or os.path.isjunction(current_path):
            return

        # Проверяем, существует ли папка
        if not os.path.isdir(current_path):
            return

        # Отмечаем папку как посещённую
        visited.add(path_id)

        # Добавляем путь в историю
        history.append(current_path)

        # Передаём текущий путь и копию истории
        yield current_path, history.copy()

        # Получаем содержимое текущей папки
        try:
            with os.scandir(current_path) as items:
                for item in items:
                    try:
                        full_path = os.path.join(current_path, item.name)

                        # Проверяем, является ли элемент папкой
                        if item.is_dir(follow_symlinks=False):

                            # Рекурсивно обрабатываем вложенную папку
                            yield from explore(full_path)

                    except OSError:
                        # Пропускаем элементы, к которым нет доступа
                        continue

        except OSError:
            # Если папку нельзя прочитать, продолжаем работу
            return

    # Запускаем рекурсивный обход с начального пути
    yield from explore(start_path)


def analyze_windows_structure_recursive(
        path: str,
        pattern: str = "*",
        level: int = 0
) -> List[Tuple[int, str, str]]:

    """Recursive analysis of directory structure with pattern-based search"""

    result = []
    visited: Set[str] = set()

    def analyze(current_path, current_level):

        current_path = os.path.abspath(current_path)

        if not os.path.isdir(current_path):
            return

        path_id = os.path.normcase(os.path.realpath(current_path))

        if path_id in visited:
            return

        visited.add(path_id)

        try:
            info = os.stat(current_path, follow_symlinks=False)

            attributes = getattr(info, "st_file_attributes", 0)

            element_type = "DIR"

            if attributes & getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0):
                element_type = "SYSTEM_DIR"
            elif attributes & getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0):
                element_type = "HIDDEN_DIR"

            if fnmatch.fnmatch(os.path.basename(current_path), pattern):
                result.append((current_level, element_type, current_path))

            with os.scandir(current_path) as items:
                for item in items:
                    try:
                        full_path = os.path.join(current_path, item.name)

                        if item.is_symlink() or os.path.isjunction(full_path):
                            continue

                        info = item.stat(follow_symlinks=False)

                        if item.is_dir(follow_symlinks=False):
                            analyze(full_path, current_level + 1)

                        elif fnmatch.fnmatch(item.name, pattern):
                            attributes = getattr(info, "st_file_attributes", 0)

                            element_type = "FILE"

                            if attributes & getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0):
                                element_type = "SYSTEM_FILE"
                            elif attributes & getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0):
                                element_type = "HIDDEN_FILE"

                            result.append((
                                current_level + 1,
                                element_type,
                                full_path
                            ))

                    except OSError:
                        continue

        except OSError:
            return

    analyze(path, level)

    return result
