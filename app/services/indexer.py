
from pathlib import Path

from sqlalchemy.orm import Session

from app.crud import code_file as code_file_crud
from app.crud import repository as repository_crud
from app.services.scanner import scan_repository
from app.services.parser import parse_python_code


def index_repository(
    db: Session,
    repository_id: int,
) -> dict:
    """增量扫描指定代码仓库并更新代码索引。"""

    # 1. 查询仓库信息
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise ValueError(
            f"Repository {repository_id} not found"
        )

    if not repository.local_path:
        raise ValueError(
            "Repository local_path is not configured"
        )

    root_path = Path(
        repository.local_path
    ).expanduser().resolve()

    # 2. 扫描仓库文件
    scanned_files = scan_repository(
        root_path
    )

    # 3. 获取数据库中已有的索引
    existing_records = code_file_crud.get_all_code_files(
        db,
        repository_id,
    )

    existing_by_path = {
        record.relative_path: record
        for record in existing_records
    }

    scanned_paths = set()
    index_data = []

    # 统计信息
    new_file_count = 0
    updated_file_count = 0
    unchanged_file_count = 0

    python_file_count = 0
    python_parse_success_count = 0
    python_parse_error_count = 0
    python_parse_skipped_count = 0
    parse_errors: list[dict[str, str]] = []

    # 4. 逐个判断文件是否发生变化
    for file_info in scanned_files:

        relative_path = file_info["relative_path"]

        scanned_paths.add(relative_path)

        language = file_info["language"]

        if language == "python":
            python_file_count += 1

        # 查询数据库中是否已有该文件
        existing_record = existing_by_path.get(
            relative_path
        )

        # 5. 判断文件内容是否发生变化
        if (
            existing_record is not None
            and existing_record.content_hash
            == file_info["content_hash"]
            and existing_record.language == language
        ):
            unchanged_file_count += 1

            if language == "python":
                python_parse_skipped_count += 1

            continue

        # 6. 新文件或发生变化的文件才进行解析
        symbols = []
        imports = []

        if language == "python":

            parse_result = parse_python_code(
                file_info["content"]
            )

            symbols = parse_result["symbols"]
            imports = parse_result["imports"]

            if parse_result["parse_error"] is None:

                python_parse_success_count += 1

            else:

                python_parse_error_count += 1

                parse_errors.append({
                    "file": relative_path,
                    "error_type": (
                        parse_result.get("parse_error_type")
                        or "UnknownError"
                    ),
                    "error": parse_result["parse_error"],
                })

        # 7. 整理需要写入数据库的数据
        index_data.append({
            "relative_path": relative_path,
            "language": language,
            "file_size": file_info["file_size"],
            "content_hash": file_info["content_hash"],
            "symbols": symbols,
            "imports": imports,
        })

        if existing_record is None:
            new_file_count += 1
        else:
            updated_file_count += 1

    # 8. 批量新增或更新索引
    indexed_records = code_file_crud.upsert_code_files(
        db,
        repository_id,
        index_data,
    )

    # 9. 检查数据库中是否存在已经删除的文件
    deleted_paths = []

    for relative_path in existing_by_path:

        if relative_path in scanned_paths:
            continue

        # 检查文件在磁盘上是否仍然存在
        file_path = (
            root_path / relative_path
        ).resolve()

        # 防止路径超出仓库根目录
        try:
            file_path.relative_to(root_path)
        except ValueError:
            continue

        # 只有磁盘上确实不存在的文件才删除索引
        if not file_path.exists():
            deleted_paths.append(relative_path)

    # 10. 删除失效索引
    deleted_file_count = code_file_crud.delete_code_files(
        db,
        repository_id,
        deleted_paths,
    )

    # 11. 返回索引统计信息
    return {
        "repository_id": repository_id,
        "scanned_count": len(scanned_files),
        "indexed_count": len(indexed_records),
        "new_file_count": new_file_count,
        "updated_file_count": updated_file_count,
        "unchanged_file_count": unchanged_file_count,
        "deleted_file_count": deleted_file_count,
        "python_file_count": python_file_count,
        "python_parse_success_count": python_parse_success_count,
        "python_parse_error_count": python_parse_error_count,
        "python_parse_skipped_count": python_parse_skipped_count,
        "parse_errors": parse_errors,
    }
