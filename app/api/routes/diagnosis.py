
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.crud import repository as repository_crud
from app.services.diagnosis import diagnose_repository
from app.services.llm_client import LLMClientError

from app.schemas.diagnosis import (
    ProblemDiagnosisRequest,
    DiagnosisResponse,
    ProblemDiagnosisResponse,
)

from app.services.problem_context_service import (
    retrieve_problem_context_with_understanding,
)

from app.services.query_understanding import (
    QueryUnderstandingError,
)

from app.services.diagnosis_parser import (
    DiagnosisParserError,
)

router = APIRouter(
    prefix="/api/v1/repositories",
    tags=["Diagnosis"],
)


@router.post(
    "/{repository_id}/diagnose",
    status_code=status.HTTP_200_OK,
    response_model=DiagnosisResponse,
)
def run_repository_diagnosis(
    repository_id: int,
    db: Session = Depends(get_db),
):
    """执行指定代码仓库的 Bug 诊断。"""

    # 1. 检查仓库是否存在
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    # 2. 检查仓库本地路径
    if not repository.local_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Repository local path is not configured",
        )

    # 3. 执行 Bug 诊断
    try:
        result = diagnose_repository(
            repository_path=repository.local_path,
        )

    except (FileNotFoundError, NotADirectoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except (
            LLMClientError,
            DiagnosisParserError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    # 4. 返回诊断结果
    return result

@router.post(
    "/{repository_id}/diagnose/problem",
    status_code=status.HTTP_200_OK,
    response_model=ProblemDiagnosisResponse,
)
def run_problem_driven_diagnosis(
    repository_id: int,
    request: ProblemDiagnosisRequest,
    db: Session = Depends(get_db),
):
    """根据用户描述检索相关代码并执行 Bug 诊断。"""

    # 1. 检查仓库是否存在
    repository = repository_crud.get_repository(
        db,
        repository_id,
    )

    if repository is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found",
        )

    # 2. 检查仓库本地路径
    if not repository.local_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Repository local path is not configured",
        )

    try:
        # 3. 理解用户问题并检索相关代码
        problem_context = (
            retrieve_problem_context_with_understanding(
                db=db,
                repository_id=repository_id,
                problem_description=request.problem_description,
            )
        )

        # 4. 结合问题上下文执行 Bug 诊断
        result = diagnose_repository(
            repository_path=repository.local_path,
            problem_context=problem_context,
        )

    except (FileNotFoundError, NotADirectoryError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except (
        LLMClientError,
        QueryUnderstandingError,
        DiagnosisParserError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    # 5. 返回诊断结果及问题检索信息
    result["problem_context"] = {
        "problem_description": problem_context.get(
            "problem_description",
            "",
        ),
        "problem_summary": problem_context.get(
            "problem_summary",
            "",
        ),
        "search_terms": problem_context.get(
            "search_terms",
            [],
        ),
        "retrieval": problem_context.get(
            "retrieval",
            {},
        ),
        "pipeline_summary": problem_context.get(
            "pipeline_summary",
            {},
        ),
    }

    return result