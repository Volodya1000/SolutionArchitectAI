"""Public surface exercised by architecture.py against pinned mccabe 0.7.0."""

from ast import AST

class PathGraph:
    def complexity(self) -> int: ...

class PathGraphingAstVisitor:
    graphs: dict[str, PathGraph]
    def preorder(self, tree: AST, visitor: PathGraphingAstVisitor) -> None: ...
