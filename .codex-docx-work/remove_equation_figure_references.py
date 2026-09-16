from __future__ import annotations

import sys
import re
from pathlib import Path

from docx import Document


def remove_paragraph(paragraph) -> None:
    element = paragraph._element
    element.getparent().remove(element)


def replace_paragraph_text(paragraph, text: str) -> None:
    paragraph.text = text


def main() -> None:
    source = Path(sys.argv[1])
    output = Path(sys.argv[2])
    doc = Document(source)

    equation_intro = next(
        p for p in doc.paragraphs
        if p.text.startswith("Figure 1 collects the principal equations")
    )
    replace_paragraph_text(
        equation_intro,
        "The equations below define the principal measures used in this analysis. "
        "In the net-sentiment equation, P, N, and U denote positive, negative, and "
        "neutral observations for aspect a. In association analysis, n denotes a "
        "count and N denotes the number of review transactions. For clustering, x "
        "is an entity metric, C is a cluster, and the centroid is represented by "
        "the Greek letter mu.",
    )

    equation_caption = next(
        p for p in doc.paragraphs
        if p.text.startswith("Figure 1: Equations used for sentiment")
    )
    remove_paragraph(equation_caption)

    # With the equation image no longer treated as a figure, renumber the six
    # remaining real figures so the sequence begins at Figure 1.
    figure_pattern = re.compile(r"Figure ([2-7])")
    for paragraph in doc.paragraphs:
        text = paragraph.text
        if "Figure" not in text:
            continue
        text = figure_pattern.sub(
            lambda match: f"Figure {int(match.group(1)) - 1}",
            text,
        )
        if text != paragraph.text:
            replace_paragraph_text(paragraph, text)

    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


if __name__ == "__main__":
    main()
