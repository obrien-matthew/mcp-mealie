"""Tests for MCP server setup."""

import json
import uuid
from importlib.metadata import version
from unittest.mock import MagicMock, patch

import pytest

from mealie_mcp.client import MealieError
from mealie_mcp.server import (
    get_server_version,
    mcp,
    set_recipe_ingredients,
    set_recipe_instructions,
    set_recipe_notes,
    set_recipe_organizers,
)


class TestServerCreation:
    def test_server_exists(self):
        assert mcp is not None

    def test_server_name(self):
        assert mcp.name == "mcp-mealie"


class TestGetServerVersion:
    def test_returns_installed_version(self):
        assert get_server_version() == version("mcp-mealie")


class TestRegisteredTools:
    EXPECTED = {
        # diagnostics
        "get_about",
        "get_server_version",
        "whoami",
        # recipes
        "list_recipes",
        "get_recipe",
        "create_recipe",
        "create_recipe_from_url",
        "update_recipe",
        "delete_recipe",
        "set_recipe_rating",
        "set_recipe_ingredients",
        "set_recipe_ingredients_parsed",
        "set_recipe_instructions",
        "set_recipe_notes",
        "set_recipe_organizers",
        "parse_recipe_ingredients",
        # cookbooks
        "list_cookbooks",
        "get_cookbook",
        "create_cookbook",
        "update_cookbook",
        "delete_cookbook",
        # meal plans
        "list_mealplans",
        "get_mealplan",
        "create_mealplan",
        "update_mealplan",
        "delete_mealplan",
        # meal plan rules
        "list_mealplan_rules",
        "get_mealplan_rule",
        "create_mealplan_rule",
        "update_mealplan_rule",
        "delete_mealplan_rule",
        # shopping lists
        "list_shopping_lists",
        "get_shopping_list",
        "create_shopping_list",
        "update_shopping_list",
        "delete_shopping_list",
        "add_recipe_to_shopping_list",
        "remove_recipe_from_shopping_list",
        # shopping items
        "list_shopping_items",
        "get_shopping_item",
        "create_shopping_item",
        "create_shopping_items_bulk",
        "update_shopping_item",
        "delete_shopping_item",
        # parser
        "parse_ingredient",
        "parse_ingredients",
        # categories
        "list_categories",
        "get_category",
        "create_category",
        "update_category",
        "delete_category",
        # tags
        "list_tags",
        "get_tag",
        "create_tag",
        "update_tag",
        "delete_tag",
        # tools
        "list_tools",
        "get_tool",
        "create_tool",
        "update_tool",
        "delete_tool",
        # foods
        "list_foods",
        "get_food",
        "create_food",
        "update_food",
        "delete_food",
        # units
        "list_units",
        "get_unit",
        "create_unit",
        "update_unit",
        "delete_unit",
        # labels
        "list_labels",
        "get_label",
        "create_label",
        "update_label",
        "delete_label",
    }

    async def _tool_names(self) -> set[str]:
        tools = await mcp.list_tools()
        return {t.name for t in tools}

    def test_all_tools_registered(self):
        import asyncio

        names = asyncio.run(self._tool_names())
        missing = self.EXPECTED - names
        assert not missing, f"missing tools: {missing}"


@pytest.fixture
def mock_client():
    """Patch _get_client to return a MagicMock; yield the mock."""
    fake = MagicMock()
    fake.update_recipe.return_value = {"slug": "soup", "name": "Soup"}
    with patch("mealie_mcp.server._get_client", return_value=fake):
        yield fake


class TestSetRecipeIngredients:
    def test_builds_patch(self, mock_client):
        set_recipe_ingredients("soup", json.dumps(["1 cup flour", "2 eggs"]))
        slug, patch_arg = mock_client.update_recipe.call_args.args
        assert slug == "soup"
        assert patch_arg == {
            "recipeIngredient": [
                {
                    "note": "1 cup flour",
                    "display": "1 cup flour",
                    "originalText": "1 cup flour",
                },
                {"note": "2 eggs", "display": "2 eggs", "originalText": "2 eggs"},
            ]
        }

    def test_rejects_empty(self, mock_client):
        with pytest.raises(ValueError, match="cannot be empty"):
            set_recipe_ingredients("soup", "[]")
        mock_client.update_recipe.assert_not_called()

    def test_rejects_non_strings(self, mock_client):
        with pytest.raises(ValueError, match="JSON array of strings"):
            set_recipe_ingredients("soup", "[1, 2]")
        mock_client.update_recipe.assert_not_called()


class TestSetRecipeInstructions:
    def test_builds_patch(self, mock_client):
        set_recipe_instructions("soup", json.dumps(["Boil water", "Add carrots"]))
        _, patch_arg = mock_client.update_recipe.call_args.args
        assert "recipeInstructions" in patch_arg
        steps = patch_arg["recipeInstructions"]
        assert len(steps) == 2
        assert [s["text"] for s in steps] == ["Boil water", "Add carrots"]
        # Each step must carry the full RecipeStep shape Mealie's PATCH
        # validator expects (a step missing id/title/summary/refs
        # caused 500 TypeError on the server).
        for step in steps:
            assert step["title"] == ""
            assert step["summary"] == ""
            assert step["ingredientReferences"] == []
            # id is a uuid4 string
            uuid.UUID(step["id"])

    def test_auto_splits_header_into_summary(self, mock_client):
        # Per-step header goes into `summary`, not `title` (which is
        # reserved for section dividers). `title` stays empty.
        set_recipe_instructions(
            "soup",
            json.dumps(["Press the tofu: Drain and wrap in a clean towel."]),
        )
        _, patch_arg = mock_client.update_recipe.call_args.args
        step = patch_arg["recipeInstructions"][0]
        assert step["title"] == ""
        assert step["summary"] == "Press the tofu"
        assert step["text"] == "Drain and wrap in a clean towel."

    def test_does_not_split_long_or_punctuated_prefix(self, mock_client):
        # "Bring..." is too long and contains a period, so the colon
        # later in the line shouldn't trigger an auto-split.
        prose = (
            "Bring a large pot of water to a rolling boil. Cook noodles "
            "until al dente: usually 4-5 minutes."
        )
        set_recipe_instructions("soup", json.dumps([prose]))
        _, patch_arg = mock_client.update_recipe.call_args.args
        step = patch_arg["recipeInstructions"][0]
        assert step["title"] == ""
        assert step["summary"] == ""
        assert step["text"] == prose

    def test_accepts_explicit_dict_form(self, mock_client):
        set_recipe_instructions(
            "soup",
            json.dumps(
                [
                    {
                        "title": "Steak section",
                        "summary": "Cook the steak",
                        "text": "Sear 3 min/side",
                    }
                ]
            ),
        )
        _, patch_arg = mock_client.update_recipe.call_args.args
        step = patch_arg["recipeInstructions"][0]
        # Dict form is taken verbatim -- no auto-split.
        assert step["title"] == "Steak section"
        assert step["summary"] == "Cook the steak"
        assert step["text"] == "Sear 3 min/side"

    def test_rejects_empty(self, mock_client):
        with pytest.raises(ValueError, match="cannot be empty"):
            set_recipe_instructions("soup", "[]")
        mock_client.update_recipe.assert_not_called()


class TestSetRecipeNotes:
    def test_builds_patch_with_titles(self, mock_client):
        set_recipe_notes(
            "soup",
            json.dumps(
                [
                    {"title": "Tip", "text": "Toast spices first."},
                    {"text": "Untitled note."},
                ]
            ),
        )
        _, patch_arg = mock_client.update_recipe.call_args.args
        assert patch_arg == {
            "notes": [
                {"text": "Toast spices first.", "title": "Tip"},
                {"text": "Untitled note."},
            ]
        }

    def test_rejects_missing_text(self, mock_client):
        with pytest.raises(ValueError, match="with at least 'text'"):
            set_recipe_notes("soup", json.dumps([{"title": "T"}]))
        mock_client.update_recipe.assert_not_called()


def _page(items, total_pages=1):
    return {"items": items, "total_pages": total_pages}


@pytest.fixture
def organizer_client(mock_client):
    """mock_client preloaded with a recipe and existing categories/tags."""
    mock_client.get_recipe.return_value = {
        "slug": "soup",
        "groupId": "g-1",
        "recipeCategory": [{"id": "c-dinner", "name": "Dinner", "slug": "dinner"}],
        "tags": [{"id": "t-quick", "name": "Quick", "slug": "quick", "groupId": "g-1"}],
    }
    mock_client.list_categories.return_value = _page(
        [
            {"id": "c-dinner", "name": "Dinner", "slug": "dinner"},
            {"id": "c-soup", "name": "Soup", "slug": "soup"},
        ]
    )
    mock_client.list_tags.return_value = _page(
        [{"id": "t-quick", "name": "Quick", "slug": "quick"}]
    )
    mock_client.create_category.side_effect = lambda body: {
        "id": f"c-new-{body['name']}",
        "name": body["name"],
        "slug": body["name"].lower(),
    }
    mock_client.create_tag.side_effect = lambda body: {
        "id": f"t-new-{body['name']}",
        "name": body["name"],
        "slug": body["name"].lower(),
    }
    return mock_client


class TestSetRecipeOrganizers:
    def test_merges_existing_and_matches_case_insensitively(self, organizer_client):
        out = set_recipe_organizers("soup", categories=["soup"], tags=["QUICK"])
        _, patch_arg = organizer_client.update_recipe.call_args.args
        assert patch_arg == {
            "recipeCategory": [
                {"id": "c-dinner", "name": "Dinner", "slug": "dinner"},
                {"id": "c-soup", "name": "Soup", "slug": "soup"},
            ],
            # Already present by id: not duplicated.
            "tags": [{"id": "t-quick", "name": "Quick", "slug": "quick"}],
        }
        organizer_client.create_category.assert_not_called()
        organizer_client.create_tag.assert_not_called()
        assert out["created_organizers"] == {"categories": [], "tags": []}

    def test_creates_missing_organizers(self, organizer_client):
        out = set_recipe_organizers("soup", categories=["Vegan"], tags=["Spicy"])
        organizer_client.create_category.assert_called_once_with({"name": "Vegan"})
        organizer_client.create_tag.assert_called_once_with({"name": "Spicy"})
        _, patch_arg = organizer_client.update_recipe.call_args.args
        assert patch_arg["recipeCategory"][-1] == {
            "id": "c-new-Vegan",
            "name": "Vegan",
            "slug": "vegan",
        }
        assert patch_arg["tags"] == [
            {"id": "t-quick", "name": "Quick", "slug": "quick"},
            {"id": "t-new-Spicy", "name": "Spicy", "slug": "spicy"},
        ]
        assert out["created_organizers"] == {
            "categories": ["Vegan"],
            "tags": ["Spicy"],
        }

    def test_dedupes_input_names(self, organizer_client):
        set_recipe_organizers("soup", tags=["Spicy", " spicy ", ""])
        organizer_client.create_tag.assert_called_once_with({"name": "Spicy"})

    def test_tags_only_keeps_existing_categories(self, organizer_client):
        set_recipe_organizers("soup", tags=["Quick"])
        organizer_client.list_categories.assert_not_called()
        _, patch_arg = organizer_client.update_recipe.call_args.args
        assert patch_arg["recipeCategory"] == [
            {"id": "c-dinner", "name": "Dinner", "slug": "dinner"}
        ]

    def test_walks_all_pages(self, organizer_client):
        organizer_client.list_tags.side_effect = [
            _page([{"id": "t-a", "name": "A", "slug": "a"}], total_pages=2),
            _page([{"id": "t-b", "name": "B", "slug": "b"}], total_pages=2),
        ]
        set_recipe_organizers("soup", tags=["B"])
        assert organizer_client.list_tags.call_count == 2
        organizer_client.create_tag.assert_not_called()

    def test_retries_with_group_id_on_500(self, organizer_client):
        organizer_client.update_recipe.side_effect = [
            MealieError("update_recipe(soup) failed (500): group_id", 500),
            {"slug": "soup", "name": "Soup"},
        ]
        set_recipe_organizers("soup", tags=["Spicy"])
        assert organizer_client.update_recipe.call_count == 2
        _, retry_patch = organizer_client.update_recipe.call_args.args
        assert all(t["groupId"] == "g-1" for t in retry_patch["tags"])

    def test_other_errors_propagate(self, organizer_client):
        organizer_client.update_recipe.side_effect = MealieError("boom", 422)
        with pytest.raises(MealieError):
            set_recipe_organizers("soup", tags=["Spicy"])
        assert organizer_client.update_recipe.call_count == 1

    def test_rejects_empty(self, organizer_client):
        with pytest.raises(ValueError, match="no categories or tags"):
            set_recipe_organizers("soup", categories=[], tags=["  "])
        organizer_client.get_recipe.assert_not_called()
        organizer_client.update_recipe.assert_not_called()
