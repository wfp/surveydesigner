import io

from openpyxl import Workbook
from questions.const import QuestionType
from questions.models import RootQuestion, SubQuestion
from questions.services import XMLConversion


def test_aggregate_question_types_convert_to_calculate_without_changing_formula():
    root_question = RootQuestion(
        type=QuestionType.AGGREGATE,
        calculation="sum(${member})",
    )
    sub_question = SubQuestion(root_question=root_question)

    assert root_question.get_xls_type() == QuestionType.CALCULATE
    assert sub_question.get_xls_type() == QuestionType.CALCULATE
    assert (
        RootQuestion(type=QuestionType.INTEGER).get_xls_type() == QuestionType.INTEGER
    )
    assert (
        RootQuestion(type=QuestionType.CALCULATE).get_xls_type()
        == QuestionType.CALCULATE
    )
    assert (
        SubQuestion(
            root_question=RootQuestion(type=QuestionType.INTEGER)
        ).get_xls_type()
        == QuestionType.INTEGER
    )

    workbook = Workbook()
    survey_sheet = workbook.active
    survey_sheet.title = "survey"
    survey_sheet.append(["type", "name", "label", "calculation"])
    survey_sheet.append(["integer", "member", "Member", ""])
    survey_sheet.append(
        [
            root_question.get_xls_type(),
            "total",
            "Total",
            root_question.calculation,
        ]
    )
    workbook.create_sheet("choices").append(["list_name", "name", "label"])
    settings_sheet = workbook.create_sheet("settings")
    settings_sheet.append(["form_title", "form_id", "version"])
    settings_sheet.append(["Test", "test", "1"])

    xlsx_file = io.BytesIO()
    workbook.save(xlsx_file)
    xlsx_file.seek(0)

    conversion = XMLConversion(xlsx_file)
    xml = conversion.run()

    assert xml
    assert conversion.errors == []
    assert 'calculate="sum( /data/member )"' in xml
