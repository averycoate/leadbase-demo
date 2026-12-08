"""Shared pieces for the AI features: the plain-English rule and JSON schema helpers."""

from pathlib import Path

PROMPTS = Path(__file__).parent / "prompts"


def prompt(name):
    """The AI instructions in prompts/<name>.txt."""
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8").strip()


PLAIN = prompt("plain")
STR = {"type": "string"}
INT = {"type": "integer"}
BOOL = {"type": "boolean"}


def obj(**fields):
    """A JSON schema object where every field is required and nothing else is allowed."""
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def list_of(item):
    return {"type": "array", "items": item}


def one_of(values):
    return {"type": "string", "enum": list(values)}
