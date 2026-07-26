"""Run AURUM locally with `python -m api` after installing API extras."""

from __future__ import annotations


def main() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError(
            "Install API dependencies with: pip install -e '.[api]'"
        ) from exc
    uvicorn.run("api.app:app", host="0.0.0.0", port=8080, reload=False)


if __name__ == "__main__":
    main()
