"""Deterministic skill normalisation (alias dictionary) and small text helpers."""
from __future__ import annotations

import re

ALIASES = {
    "js": "JavaScript", "javascript": "JavaScript", "ecmascript": "JavaScript",
    "ts": "TypeScript", "typescript": "TypeScript",
    "py": "Python", "python3": "Python", "python": "Python",
    "reactjs": "React", "react.js": "React", "react": "React",
    "nextjs": "Next.js", "next.js": "Next.js", "next": "Next.js",
    "nodejs": "Node.js", "node.js": "Node.js", "node": "Node.js",
    "expressjs": "Express", "express": "Express",
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "psql": "PostgreSQL",
    "mongo": "MongoDB", "mongodb": "MongoDB", "mysql": "MySQL", "sqlite": "SQLite",
    "docker": "Docker", "k8s": "Kubernetes", "kubernetes": "Kubernetes",
    "gh actions": "GitHub Actions", "github actions": "GitHub Actions", "ci/cd": "CI/CD",
    "pytorch": "PyTorch", "torch": "PyTorch", "tensorflow": "TensorFlow", "tf": "TensorFlow",
    "sklearn": "scikit-learn", "scikit-learn": "scikit-learn",
    "rag": "RAG", "llm": "LLM", "llms": "LLM", "nlp": "NLP",
    "aws": "AWS", "gcp": "GCP", "azure": "Azure",
    "html": "HTML", "css": "CSS", "tailwind": "Tailwind CSS", "tailwindcss": "Tailwind CSS",
    "c++": "C++", "cpp": "C++", "c#": "C#", "java": "Java", "go": "Go", "golang": "Go",
    "git": "Git", "github": "GitHub", "rest": "REST", "rest api": "REST", "restful": "REST",
    "graphql": "GraphQL", "redis": "Redis", "celery": "Celery", "sql": "SQL",
    "streamlit": "Streamlit", "pandas": "pandas", "numpy": "NumPy",
    "langchain": "LangChain", "langgraph": "LangGraph", "ollama": "Ollama",
    "supabase": "Supabase", "firebase": "Firebase", "flutter": "Flutter",
}


def norm_skill(s: str) -> str:
    key = re.sub(r"\s+", " ", s.strip().lower())
    return ALIASES.get(key, s.strip())


def norm_skills(items) -> list[str]:
    seen, out = set(), []
    for s in items or []:
        n = norm_skill(str(s))
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


KNOWN_SKILLS = sorted(set(ALIASES.values()), key=len, reverse=True)


def find_skills(text: str) -> list[str]:
    """Deterministic skill spotting: whole-word alias matches in free text."""
    found, low = [], text.lower()
    for alias, canon in ALIASES.items():
        pat = r"(?<![A-Za-z0-9+#.])" + re.escape(alias) + r"(?![A-Za-z0-9+#])"
        if re.search(pat, low) and canon not in found:
            found.append(canon)
    return found


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", text.lower())
