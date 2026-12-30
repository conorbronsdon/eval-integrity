"""Family-aware author guard, used at generation and again by every run."""


def family_key(model_id):
    # The vendor prefix. It bars every size and snapshot from the author's lab
    # (e.g. "acme-tool-1-0613" and "acme-tool-mini" -> "acme").
    return model_id.split("-")[0]


def assert_author_allowed(author, contestants):
    author_fam = family_key(author)
    banned = {family_key(c) for c in contestants}
    if author_fam in banned:
        raise ValueError(f"author family {author_fam} is a contestant")
