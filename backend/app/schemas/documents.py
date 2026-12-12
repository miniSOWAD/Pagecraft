from pydantic import BaseModel, Field


class ReorderPagesIn(BaseModel):
    page_ids: list[str] = Field(min_length=1, max_length=180)


class DeletePagesIn(BaseModel):
    page_ids: list[str] = Field(min_length=1, max_length=180)


class CreatePageIn(BaseModel):
    position: int = Field(ge=0, le=180)
    page_type: str = Field(pattern="^(text|blank)$")
    title: str = Field(default="", max_length=120)
    content: str = Field(default="", max_length=12000)


class RenameDocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class DeletePageRangeIn(BaseModel):
    from_page: int = Field(ge=1, le=180)
    to_page: int = Field(ge=1, le=180)
