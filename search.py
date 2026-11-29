import codecs
import ctypes
import fnmatch
import hashlib
import io
import math
import os
import re
import stat
from collections import Counter
from functools import lru_cache
from typing import Any, Dict, Iterator, List, Set, Tuple
import analysis
import navigation
import utils

def _get_files(path: str) -> List[str]:
    """Recursively collect file paths from Windows folders."""

    # Получаем содержимое папки через модуль навигации.
    success, items = navigation.list_directory(path)

    if not success:
        return []

    files = []

    for item in items:
        file_path = os.path.join(path, item['name'])

        # Пропускаем ссылки, чтобы не попасть в бесконечный цикл.
        if os.path.islink(file_path) or os.path.isjunction(file_path):
            continue

        if item['type'] == 'file':
            files.append(file_path)

        elif item['type'] == 'directory':
            # Вызываем эту же функцию для вложенной папки.
            files.extend(_get_files(file_path))

    return files

def _inside_folder(file_path: str, folder: str) -> bool:
    """Check whether a file is located inside a folder."""

    # Сравниваем полные пути без учёта регистра Windows.
    file_path = os.path.normcase(os.path.abspath(file_path))
    folder = os.path.normcase(os.path.abspath(folder))

    try:
        return os.path.commonpath([file_path, folder]) == folder
    except ValueError:
        # Пути на разных дисках не имеют общего корня.
        return False

def find_files_windows(pattern: str, path: str, case_sensitive: bool = False) -> List[str]:
    """Find files by Windows wildcard patterns."""

    # Аналитик считает файлы для отображения прогресса.
    success, total = analysis.count_files(path)
    checked = 0
    results = []

    if not case_sensitive:
        pattern = pattern.casefold()

    for file_path in _get_files(path):
        checked += 1
        name = os.path.basename(file_path)

        # В Windows поиск обычно не зависит от регистра букв.
        if not case_sensitive:
            name = name.casefold()

        if fnmatch.fnmatchcase(name, pattern):
            results.append(file_path)

        if success and checked % 1000 == 0:
            print(f'Проверено файлов: {checked} из {total}')

    if success:
        print(f'Поиск завершён. Проверено файлов: {checked} из {total}')

    return results

def find_by_windows_extension(extensions: List[str], path: str) -> List[str]:
    """Find files with selected Windows extensions."""

    # Приводим расширения к виду '.txt', '.exe' и т. д.
    wanted = []

    for extension in extensions:
        extension = extension.strip().lower()

        if not extension:
            continue

        if not extension.startswith('.'):
            extension = '.' + extension

        wanted.append(extension)

    if not wanted:
        return []

    # Проверяем статистику, чтобы избежать ненужного поиска.
    success, types = analysis.analyze_windows_file_types(path)

    if success and not any(extension in types for extension in wanted):
        return []

    results = []

    for file_path in _get_files(path):
        extension = os.path.splitext(file_path)[1].lower()

        if extension in wanted:
            results.append(file_path)

    return results

def find_large_files_windows(min_size_mb: float, path: str) -> List[Dict[str, Any]]:
    """Find files at least as large as the given size in MB."""

    # Переводим мегабайты в байты для сравнения размеров.
    minimum = min_size_mb * 1024 * 1024
    results = []

    # Если вся папка меньше порога, подходящих файлов нет.
    success, total_bytes = analysis.count_bytes(path)

    if success and total_bytes < minimum:
        return []

    for file_path in _get_files(path):
        try:
            size = os.path.getsize(file_path)
        except OSError:
            # Недоступные файлы пропускаем.
            continue

        if size >= minimum:
            results.append({
                'path': file_path,
                'size_mb': round(size / (1024 * 1024), 2),
                'type': os.path.splitext(file_path)[1].lower()
            })

    return results

def find_windows_system_files(path: str) -> List[str]:
    """Find Windows system executables, libraries and drivers."""

    # Учитываем Windows и папки установленных программ.
    system_folders = [
        os.environ.get('SystemRoot', 'C:\\Windows'),
        os.environ.get('ProgramFiles', 'C:\\Program Files'),
        os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)')
    ]

    # Пользовательские специальные папки не считаем системными.
    user_folders = navigation.get_windows_special_folders().values()
    extensions = ['.exe', '.dll', '.sys']
    results = []

    for file_path in _get_files(path):
        extension = os.path.splitext(file_path)[1].lower()

        if extension not in extensions:
            continue

        in_system_folder = any(_inside_folder(file_path, folder) for folder in system_folders)
        in_user_folder = any(_inside_folder(file_path, folder) for folder in user_folders)

        try:
            attributes = os.stat(file_path).st_file_attributes
            is_system = bool(attributes & stat.FILE_ATTRIBUTE_SYSTEM)
        except (OSError, AttributeError):
            is_system = False

        # Ищем файлы из системных папок или с системным атрибутом.
        if is_system or (in_system_folder and not in_user_folder):
            results.append(file_path)

    return results

def format_windows_search_results(results: List, search_type: str) -> None:
    """Print found files with sizes and Windows attributes."""

    print(f'\nРезультаты поиска: {search_type}')
    print('-' * 50)

    if not results:
        print('Ничего не найдено.')
        return

    paths = []

    for number, item in enumerate(results, 1):
        # Поиск по размеру возвращает словари, остальные — строки.
        file_path = item['path'] if isinstance(item, dict) else item
        paths.append(file_path)

        try:
            size = utils.format_size(os.path.getsize(file_path))
        except OSError:
            size = 'Недоступен'

        try:
            attributes = os.stat(file_path).st_file_attributes
        except (OSError, AttributeError):
            attributes = 0

        flags = []

        if utils.is_hidden_windows_file(file_path):
            flags.append('скрытый')

        if attributes & stat.FILE_ATTRIBUTE_SYSTEM:
            flags.append('системный')

        if attributes & stat.FILE_ATTRIBUTE_READONLY:
            flags.append('только чтение')

        print(f'{number}. {file_path}')
        print(f'   Размер: {size}')

        if flags:
            flags_text = ', '.join(flags)
            print(f'   Атрибуты: {flags_text}')

    print(f'Всего найдено: {len(results)}')

    # Показываем общую статистику атрибутов для области поиска.
    try:
        folders = [os.path.dirname(file_path) for file_path in paths]
        common_folder = os.path.commonpath(folders)
        stats = analysis.get_windows_file_attributes_stats(common_folder)
        print(f'Атрибуты в папке {common_folder} и её подпапках: {stats}')
    except ValueError:
        # Файлы на разных дисках не имеют общего каталога.
        pass

# ЭТАП 2. Рекурсивный поиск.
MAX_SEARCH_DEPTH = 50
TEXT_EXTENSIONS = {'.txt', '.log', '.md', '.csv', '.json', '.xml', '.html', '.htm', '.ini', '.cfg',
                   '.py', '.c', '.cpp', '.h', '.hpp', '.js', '.ts', '.css', '.sql', '.bat', '.ps1', '.yaml', '.yml'}
CACHE_FILE_SIZE = 256 * 1024
CACHE_LIMIT = 128
SYNONYMS = [
    ('ошибка', 'сбой', 'error', 'failure'),
    ('файл', 'документ', 'file', 'document'),
    ('отчёт', 'отчет', 'report'),
    ('поиск', 'search', 'find'),
    ('пароль', 'password'),
    ('проект', 'project'),
    ('резерв', 'копия', 'backup'),
]
CONTENT_CACHE: Dict[str, str] = {}
SEARCH_CONTEXT: Dict[str, Any] = {}
SCAN_CONTEXT: Dict[str, Any] = {}

def _io_path(path: str) -> str:
    """Prepare a Windows path for file operations."""
    path = os.path.abspath(path)
    if os.name != 'nt' or len(path) < 260 or path.startswith('\\\\?\\'):
        return path
    if path.startswith('\\\\'):
        return '\\\\?\\UNC\\' + path[2:]
    return '\\\\?\\' + path

def _walk_entries(path: str, depth: int = 0, visited: Set[str] = None,
                  errors: List[str] = None) -> Iterator[Tuple[str, bool, os.stat_result]]:
    """Recursively yield folders and files without following links."""
    if visited is None:
        visited = set()
    if depth > MAX_SEARCH_DEPTH:
        if errors is not None:
            errors.append(f'Ограничение глубины: {path}')
        return

    try:
        info = os.stat(_io_path(path), follow_symlinks=False)
        attributes = getattr(info, 'st_file_attributes', 0)
        # Не переходим по символическим ссылкам, junction и другим reparse points.
        if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return
        is_directory = stat.S_ISDIR(info.st_mode)
        if not is_directory and not stat.S_ISREG(info.st_mode):
            return
        if is_directory:
            real_path = os.path.normcase(os.path.realpath(_io_path(path)))
            if real_path in visited:
                return
            visited.add(real_path)

        yield path, is_directory, info

        if is_directory:
            with os.scandir(_io_path(path)) as items:
                for item in items:
                    child = os.path.join(path, item.name)
                    yield from _walk_entries(child, depth + 1, visited, errors)
    except OSError as error:
        if errors is not None:
            errors.append(f'{path}: {error}')

def _cache_key(path: str, info: os.stat_result) -> str:
    """Identify a file version by its path, size and timestamps."""
    return f'{os.path.normcase(path)}|{info.st_size}|{info.st_mtime_ns}|{info.st_ctime_ns}'

def _save_cache(cache: Dict, key: str, value: Any, limit: int = CACHE_LIMIT) -> None:
    """Save a value and limit the number of cache entries."""
    cache.pop(key, None)
    cache[key] = value
    while len(cache) > limit:
        del cache[next(iter(cache))]

def _text_encoding(path: str) -> str:
    """Detect UTF-8 or CP1251 without loading the whole file."""
    decoder = codecs.getincrementaldecoder('utf-8-sig')()
    utf8 = True
    with open(_io_path(path), 'rb') as file:
        for block in iter(lambda: file.read(65536), b''):
            # Нулевые байты характерны для бинарных файлов и UTF-16.
            if b'\x00' in block:
                raise UnicodeError('Файл не является поддерживаемым текстом.')
            if utf8:
                try:
                    decoder.decode(block)
                except UnicodeError:
                    utf8 = False
        if utf8:
            try:
                decoder.decode(b'', final=True)
            except UnicodeError:
                utf8 = False
    return 'utf-8-sig' if utf8 else 'cp1251'

def _read_text_lines(path: str, info: os.stat_result, cache: Dict[str, str]) -> Iterator[str]:
    """Read text line by line and cache small files."""
    key = _cache_key(path, info)
    if key in cache:
        yield from io.StringIO(cache[key])
        return

    encoding = _text_encoding(path)
    with open(_io_path(path), 'r', encoding=encoding) as file:
        if info.st_size <= CACHE_FILE_SIZE:
            text = file.read(CACHE_FILE_SIZE + 1)
            # Проверяем, не изменился ли размер файла во время чтения.
            if len(text) <= CACHE_FILE_SIZE:
                _save_cache(cache, key, text)
                yield from io.StringIO(text)
                return
            file.seek(0)
        # Большие файлы не сохраняем целиком в памяти.
        yield from file

def recursive_content_search(root_path: str, search_pattern: str,
                             file_extensions: List[str] = None,
                             content_cache: Dict[str, str] = None) -> List[Tuple[str, List[int]]]:
    """Recursively find matching lines in text files."""
    if not search_pattern:
        return []
    if content_cache is None:
        content_cache = {}

    # По умолчанию используется regex; text: включает буквальный поиск.
    if search_pattern.startswith('text:'):
        pattern = re.escape(search_pattern[5:])
    elif search_pattern.startswith('regex:'):
        pattern = search_pattern[6:]
    else:
        pattern = search_pattern
    if not pattern:
        return []
    matcher = re.compile(pattern, re.IGNORECASE)

    if file_extensions is None:
        extensions = TEXT_EXTENSIONS
    else:
        extensions = {'.' + ext.strip().lower().lstrip('.') for ext in file_extensions if ext.strip()}

    results = []
    for path, is_directory, info in _walk_entries(os.path.abspath(root_path)):
        if is_directory or os.path.splitext(path)[1].lower() not in extensions:
            continue
        try:
            lines = []
            for number, line in enumerate(_read_text_lines(path, info, content_cache), 1):
                if matcher.search(line.rstrip('\n')):
                    lines.append(number)
            if lines:
                results.append((path, lines))
        except (OSError, UnicodeError):
            continue
    return results

def _word_counts(text: str) -> Counter:
    """Count normalized words using Russian and English stemming."""
    # Результаты обработки слов кэшируются.
    return Counter(_stem_word(word) for word in re.findall(r'[a-zа-яё0-9]+', text.lower()) if len(word) <= 80)

@lru_cache(maxsize=2)
def _get_stemmer(russian: bool) -> Any:
    """Create one stemmer for each supported language."""
    from nltk.stem.snowball import EnglishStemmer, RussianStemmer
    return RussianStemmer() if russian else EnglishStemmer()

@lru_cache(maxsize=8192)
def _stem_word(word: str) -> str:
    """Reduce a word to its stem and cache the result."""
    russian = bool(re.search(r'[а-яё]', word))
    return _get_stemmer(russian).stem(word.replace('ё', 'е'))

def smart_recursive_search(root_path: str, query: str,
                           search_context: Dict[str, Any] = None,
                           relevance_threshold: float = 0.5) -> List[Tuple[str, float]]:
    """Rank text documents using TF-IDF and cosine similarity."""
    if not 0 <= relevance_threshold <= 1:
        raise ValueError('Порог релевантности должен быть от 0 до 1.')
    if search_context is None:
        search_context = {}
    query_words = _word_counts(query)
    if not query_words:
        return []

    # Добавляем синонимы из небольшого словаря проекта.
    for group in SYNONYMS:
        stems = set(_word_counts(' '.join(group)))
        if stems.intersection(query_words):
            for word in stems:
                if word not in query_words:
                    query_words[word] = 0.5

    history = search_context.setdefault('history', [])
    history_words = set(_word_counts(' '.join(history[-5:])))
    history_words.difference_update(_word_counts(query))
    index_cache = search_context.setdefault('index', {})
    result_cache = search_context.setdefault('results', {})
    text_cache = search_context.setdefault('content', {})
    documents = {}
    frequencies = Counter()
    versions = []

    # Строим индекс всех текстовых файлов через рекурсивный обход.
    for path, is_directory, info in _walk_entries(os.path.abspath(root_path)):
        if is_directory or os.path.splitext(path)[1].lower() not in TEXT_EXTENSIONS:
            continue
        key = _cache_key(path, info)
        try:
            if key in index_cache:
                words = index_cache[key]
            else:
                words = Counter()
                for line in _read_text_lines(path, info, text_cache):
                    words.update(_word_counts(line))
                # Название файла тоже является частью поискового индекса.
                words.update(_word_counts(os.path.basename(path)))
                _save_cache(index_cache, key, words)
        except (OSError, UnicodeError):
            continue
        documents[path] = words
        frequencies.update(words.keys())
        versions.append(key)

    if not documents:
        return []

    # Повторный запрос используем из кэша только при неизменном наборе файлов и контексте.
    version_hash = hashlib.sha256('\n'.join(sorted(versions)).encode('utf-8')).hexdigest()
    cache_key = repr((os.path.abspath(root_path), query, relevance_threshold, sorted(history_words), version_hash))
    if cache_key in result_cache:
        results = result_cache[cache_key].copy()
    else:
        # IDF уменьшает вес слов, встречающихся во многих документах.
        total = len(documents)
        idf = {word: math.log((total + 1) / (count + 1)) + 1 for word, count in frequencies.items()}
        query_vector = {word: count * idf[word] for word, count in query_words.items() if word in idf}
        query_length = math.sqrt(sum(weight ** 2 for weight in query_vector.values()))
        if not query_length:
            return []
        results = []

        for path, words in documents.items():
            # TF — число появлений слова, IDF — редкость слова в коллекции.
            vector = {word: count * idf[word] for word, count in words.items()}
            length = math.sqrt(sum(weight ** 2 for weight in vector.values()))
            if not length:
                continue
            product = sum(weight * vector.get(word, 0) for word, weight in query_vector.items())
            relevance = product / (length * query_length)
            # История даёт небольшой бонус только уже подходящим документам.
            if relevance > 0 and history_words.intersection(words):
                relevance = min(1.0, relevance + 0.05)
            if relevance > 0 and relevance >= relevance_threshold:
                results.append((path, relevance))

        results.sort(key=lambda item: item[1], reverse=True)
        _save_cache(result_cache, cache_key, results.copy(), 8)

    if not history or history[-1] != query:
        history.append(query)
        del history[:-10]
    return results

def _file_hash(path: str, info: os.stat_result, cache: Dict[str, str]) -> str:
    """Calculate SHA-256 in blocks and cache the file version."""
    key = _cache_key(path, info)
    if key not in cache:
        hasher = hashlib.sha256()
        with open(_io_path(path), 'rb') as file:
            for block in iter(lambda: file.read(65536), b''):
                hasher.update(block)
        _save_cache(cache, key, hasher.hexdigest())
    return cache[key]

def _broad_write_access(path: str) -> bool:
    """Check whether a Windows ACL grants broad write permissions."""
    import win32security

    descriptor = win32security.GetNamedSecurityInfo(
        _io_path(path), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION)
    acl = descriptor.GetSecurityDescriptorDacl()
    # Отсутствующая DACL означает полный доступ.
    if acl is None:
        return True
    groups = {'S-1-1-0', 'S-1-5-11', 'S-1-5-32-545'}
    write_mask = 0x40000000 | 0x10000000 | 0x2 | 0x4 | 0x10000 | 0x40000 | 0x80000
    for number in range(acl.GetAceCount()):
        header, mask, sid = acl.GetAce(number)[:3]
        # Проверяем только обычные разрешающие ACE, применимые к объекту.
        if header[0] == 0 and not header[1] & 0x08:
            if win32security.ConvertSidToStringSid(sid) in groups and mask & write_mask:
                return True
    return False

def _security_center_health() -> str:
    """Read general antivirus provider health if Windows supports it."""
    if os.name != 'nt':
        return 'Недоступно вне Windows.'
    try:
        health = ctypes.c_int()
        result = ctypes.windll.wscapi.WscGetSecurityProviderHealth(4, ctypes.byref(health))
        if result != 0:
            return f'Недоступно (HRESULT {result}).'
        states = {0: 'Норма', 1: 'Не контролируется', 2: 'Плохо', 3: 'Недостаточно данных'}
        return states.get(health.value, 'Неизвестно')
    except (OSError, AttributeError):
        return 'API недоступен.'

def recursive_security_scan(root_path: str, security_rules: Dict[str, Any],
                            scan_context: Dict[str, Any] = None) -> Dict[str, List[Dict]]:
    """Recursively report potential Windows file security anomalies."""
    if scan_context is None:
        scan_context = {}
    root_path = os.path.abspath(root_path)
    hashes = scan_context.setdefault('hashes', {})
    report = {'high': [], 'medium': [], 'low': [], 'trust_map': [], 'info': [], 'errors': []}
    errors = []
    folders = {}
    defaults = [os.environ.get('SystemRoot', 'C:\\Windows'),
                os.environ.get('ProgramFiles', 'C:\\Program Files'),
                os.environ.get('ProgramFiles(x86)', 'C:\\Program Files (x86)')]
    trusted = security_rules.get('trusted_folders', defaults)
    suspicious = security_rules.get('suspicious_folders', [])
    if not suspicious:
        suspicious = [os.environ.get(name) for name in ('TEMP', 'TMP', 'APPDATA', 'LOCALAPPDATA')]
        suspicious += list(navigation.get_windows_special_folders().values())
    suspicious = [folder for folder in suspicious if folder]
    extensions = {'.' + ext.lower().lstrip('.') for ext in
                  security_rules.get('executable_extensions', ['.exe', '.dll', '.sys', '.bat', '.ps1', '.scr'])}
    bad_hashes = {value.lower() for value in security_rules.get('bad_hashes', [])}
    acl_available = False
    try:
        import win32security
        import pywintypes
        acl_available = os.name == 'nt'
    except ImportError:
        pass
    acl_errors = 0

    for path, is_directory, info in _walk_entries(root_path, errors=errors):
        if is_directory:
            folders[path] = {'high': 0, 'medium': 0, 'low': 0}
        reasons = []
        severity = 'low'
        attributes = getattr(info, 'st_file_attributes', 0)
        if attributes & stat.FILE_ATTRIBUTE_HIDDEN:
            reasons.append('Скрытый каталог' if is_directory else 'Скрытый файл')
        executable = not is_directory and os.path.splitext(path)[1].lower() in extensions
        if executable and not any(_inside_folder(path, folder) for folder in trusted):
            reasons.append('Исполняемый файл вне доверенных каталогов')
            severity = 'medium'
        if executable and any(_inside_folder(path, folder) for folder in suspicious):
            reasons.append('Исполняемый файл в пользовательской или временной папке')
            severity = 'medium'
        if acl_available:
            try:
                if _broad_write_access(path):
                    reasons.append('ACL содержит широкое разрешение на запись')
                    severity = 'medium'
            except (OSError, ValueError, pywintypes.error):
                acl_errors += 1

        digest = ''
        if not is_directory and (reasons or (executable and bad_hashes)):
            try:
                digest = _file_hash(path, info, hashes)
                if digest in bad_hashes:
                    reasons.append('SHA-256 совпадает с заданным подозрительным хешем')
                    severity = 'high'
            except OSError as error:
                errors.append(f'{path}: {error}')
        if reasons:
            report[severity].append({'path': path, 'reasons': reasons, 'sha256': digest})
            folder = path if is_directory else os.path.dirname(path)
            if folder in folders:
                folders[folder][severity] += 1

    # Передаём статистику дочерних папок родительским и строим карту доверия.
    for folder in reversed(folders):
        parent = os.path.dirname(folder)
        counts = folders[folder]
        level = 'high' if counts['high'] else 'medium' if counts['medium'] else 'low' if counts['low'] else 'none'
        report['trust_map'].append({'path': folder, 'risk': level, 'counts': counts.copy()})
        if parent != folder and parent in folders:
            for severity in counts:
                folders[parent][severity] += counts[severity]
    report['info'].append({'acl_checked': acl_available, 'acl_errors': acl_errors,
                           'security_center': _security_center_health(),
                           'note': 'Эвристические признаки, а не доказательство заражения.'})
    report['errors'] = [{'message': error} for error in errors]
    return report

def search_menu_handler(current_path: str) -> bool:
    """Run one search menu action and return whether to continue."""

    # Показываем команды поиска и обрабатываем выбор пользователя.
    print('\nПОИСК ФАЙЛОВ')
    print(f'Текущая папка: {current_path}')
    print('1. По названию')
    print('2. По расширению')
    print('3. По размеру')
    print('4. Системные файлы')
    print('5. Статистика папки')
    print('6. По содержимому файлов')
    print('7. Интеллектуальный поиск')
    print('8. Проверка безопасности')
    print('0. Назад')

    choice = input('Команда: ').strip()

    match choice:
        case '1':
            pattern = input('Шаблон имени (* и ?): ').strip()

            if pattern:
                results = find_files_windows(pattern, current_path)
                format_windows_search_results(results, 'по названию')
            else:
                print('Введите шаблон.')

        case '2':
            value = input('Расширения через запятую: ')
            extensions = [item.strip() for item in value.split(',') if item.strip()]
            results = find_by_windows_extension(extensions, current_path)
            format_windows_search_results(results, 'по расширению')

        case '3':
            try:
                minimum = float(input('Минимальный размер в МБ: '))

                if minimum < 0:
                    raise ValueError

                results = find_large_files_windows(minimum, current_path)
                format_windows_search_results(results, 'по размеру')
            except ValueError:
                print('Введите неотрицательное число.')

        case '4':
            results = find_windows_system_files(current_path)
            format_windows_search_results(results, 'системные файлы')

        case '5':
            analysis.show_windows_directory_stats(current_path)

        case '6':
            pattern = input('Текст или regex (text: для буквального поиска): ').strip()
            value = input('Расширения через запятую (Enter — текстовые файлы): ').strip()
            extensions = value.split(',') if value else None
            try:
                results = recursive_content_search(current_path, pattern, extensions, CONTENT_CACHE)
                for path, lines in results:
                    print(f'{path}: строки {lines}')
                print(f'Всего найдено: {len(results)}')
            except re.error as error:
                print(f'Некорректное регулярное выражение: {error}')

        case '7':
            query = input('Поисковый запрос: ').strip()
            try:
                value = input('Порог от 0 до 1 (Enter — 0.5): ').strip()
                threshold = float(value) if value else 0.5
                results = smart_recursive_search(current_path, query, SEARCH_CONTEXT, threshold)
                for path, relevance in results:
                    print(f'{path}: {relevance:.2%}')
                print(f'Всего найдено: {len(results)}')
            except ValueError as error:
                print(f'Некорректный порог: {error}')
            except ImportError:
                print('Для интеллектуального поиска установите nltk: python -m pip install nltk')

        case '8':
            value = input('Подозрительные SHA-256 через запятую (Enter — без списка): ').strip()
            bad_hashes = [item.strip() for item in value.split(',') if item.strip()]
            if any(not re.fullmatch(r'[0-9a-fA-F]{64}', item) for item in bad_hashes):
                print('SHA-256 должен содержать 64 шестнадцатеричных символа.')
            else:
                report = recursive_security_scan(current_path, {'bad_hashes': bad_hashes}, SCAN_CONTEXT)
                for level in ['high', 'medium', 'low']:
                    print(f'\nУровень: {level}, найдено: {len(report[level])}')
                    for item in report[level]:
                        print(item['path'], '; '.join(item['reasons']), item['sha256'])
                print('Карта доверия:')
                for item in report['trust_map']:
                    print(item['path'], item['risk'], item['counts'])
                print('Информация:', report['info'])
                print('Пропущенные участки:', len(report['errors']))

        case '0':
            return False

        case _:
            print('Неизвестная команда.')

    return True
