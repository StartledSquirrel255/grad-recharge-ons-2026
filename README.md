# ONS Well-being Survey

This is a starter template for the ONS Well-being Survey project. It is a small Flask app. It uses the page layout of the [ONS Design System](https://service-manual.ons.gov.uk/design-system).

The template contains:

- A Flask app factory.
- The ONS Design System page layout, with a header, a footer and one example page.
- One test.

Change this README as you build your app. A new developer must be able to use it to install, run and test the app.

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/). uv installs the correct Python version for you.
- An internet connection. The pages get the ONS CSS, JavaScript and fonts from the ONS CDN.

## Install

```sh
uv sync
```

## Run the app

```sh
uv run flask --app survey run --debug
```

Open <http://127.0.0.1:5000> in a browser.

### Try the survey before the login is built

The access-code login is a separate ticket. Until it is built, you can sign in as a new test participant:

```sh
FLASK_DEV_LOGIN=1 uv run flask --app survey run --debug
```

Then select "Start the survey as a new test participant" on the home page, or go to <http://127.0.0.1:5000/dev/start>. Each visit makes a new participant. Never set `FLASK_DEV_LOGIN` outside development.

### Configuration

The app reads `FLASK_*` environment variables.

| Variable | Use |
|---|---|
| `FLASK_SECRET_KEY` | Signs the session cookie. Set it in any shared environment. Without it, the app makes a random key at start-up, so participants are signed out when it restarts. |
| `FLASK_SQLALCHEMY_DATABASE_URI` | The database. The default is `sqlite:///survey.db`, a file in the `instance` folder. |
| `FLASK_DEV_LOGIN` | Set to `1` to turn on the development login. |

The `--debug` option reloads the app when you change the code. Use it only on your computer.

## Run the tests

```sh
uv run pytest
```

## Project structure

| Path | Contents |
|---|---|
| `survey/__init__.py` | The app factory, `create_app()`. |
| `survey/routes.py` | The home page. |
| `survey/questionnaire.py` | The survey pages: intro, questions, check answers, confirmation. |
| `survey/questions.py` | The 4 questions and the 0 to 10 scale. |
| `survey/models.py` | The database model. A participant has a random ID, a hash of their access code, answers `q1` to `q4` and a status. |
| `survey/responses.py` | Saves and reads answers. The survey pages use it instead of the database directly. |
| `survey/cli.py` | `flask --app survey participants create <count>` makes participants and saves their codes to a CSV file. |
| `survey/templates/base.html` | The base layout. All pages extend it. |
| `survey/templates/index.html` | The example page. |
| `survey/design_system/` | The ONS Design System templates. Don't edit these files. |
| `scripts/update_design_system.py` | Downloads a different version of the Design System templates. |
| `tests/` | The tests. `conftest.py` has the `app` and `client` fixtures. |
| `.github/workflows/tests.yml` | Runs the tests on every push and pull request. |

## How the survey works

1. The intro page explains the survey.
2. The participant answers 4 questions, one per page, on a scale from 0 to 10. Each answer is saved when they select Continue, so they can leave and carry on later.
3. The server decides which question to show. A participant can't skip a question by changing the URL.
4. The check answers page shows every answer. The participant can change an answer here.
5. When they submit, the survey is marked complete. After that, every survey page redirects to the confirmation page, and answers can't be changed.

## Add a page

1. Add a route to `survey/routes.py`.
2. Add a template to `survey/templates/`. The template extends `base.html`, sets `page_title` and puts the page content in the `main` block.
3. Add a test to `tests/`.

## Use the ONS Design System

The Design System components are Jinja macros. Each component has a page in the [Design System documentation](https://service-manual.ons.gov.uk/design-system), with examples. There are also pages which document [patterns](https://service-manual.ons.gov.uk/design-system/patterns) of how components can be used together.

To use a component, import its macro from `components/<name>/_macro.njk`. For example, [`index.html`](survey/templates/index.html) uses the [panel](https://service-manual.ons.gov.uk/design-system/components/panel) component:

```jinja
{% from "components/panel/_macro.njk" import onsPanel %}

{% call onsPanel({ "variant": "info" }) %}
    <p>Some information.</p>
{% endcall %}
```

The documentation shows the examples in Nunjucks. The syntax is almost the same as Jinja, so you can usually copy the examples.

### Change the Design System version

The app uses Design System version 73.13.1. The version is in two places: the templates in `survey/design_system/`, and the CSS and JavaScript from the CDN. The templates set the CDN version, so the two versions are always the same.

To change the version, run this command with a version from the [Design System releases](https://github.com/ONSdigital/design-system/releases):

```sh
uv run python scripts/update_design_system.py <version>
```

Then run the tests and look at the pages. A new version can change the macro parameters.
