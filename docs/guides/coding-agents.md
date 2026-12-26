# Skills for your coding agent

Claude Code, Codex, Cursor and the like can start a project with Backroom, move yours over,
build pages and upgrade it later. But they haven't seen Backroom, and guess its options from other admin packages. So
the package brings a skill that tells them how, and this documentation, for the version you installed.

The skill is a short overview and a file for each job. An agent reads the overview, and then only
what it needs:

| Job | What your agent learns |
| --- | --- |
| [Starting a project](#start-a-new-project) | What to ask you first, the order to build in, and patterns for what's hard in most admins |
| [Moving over](#move-a-project-over) | What to look for first, the steps, and what to put in place of your templates |
| [Checking](#check-that-nothing-was-lost) | How to compare both admins, with a script that does most of it |
| [Recipes](#build-with-it) | The exact option for labels, opening rows, tabs, buttons, inlines, dashboards and live updates |
| [Branding](#build-with-it) | Your colour, logo and styles, with only the names that we promise to keep |
| [Templates](#build-with-it) | Which block to use for what, for one model or all |
| [Turbo and Stimulus](#build-with-it) | The [ten patterns](turbo.md) as steps, with the permission check in each |
| [Upgrading](#upgrade) | What to do for a new Backroom or Django, and how to use the [changelog](../project/changelog.md) |
| [Troubleshooting](#when-something-doesnt-work) | Symptoms, with cause and fix |
| [Packages](#when-something-doesnt-work) | Which [packages](packages.md) need nothing, and what to do about one we don't know |

In our trials, agents that had only this skill to go by moved nine open source projects. What
they stumbled over went back into the skill and these pages.

## Start a new project

For a tool that your team or your clients work in all day, such as a help desk, a booking desk or
stock. [Install Backroom](../tutorial.md) in a new project, then describe the people and their work,
not the tables:

> We rent out holiday homes. Three people take bookings, one looks after the homes, and cleaners
> need today's work on their phones. Two bookings can't overlap. Build the admin with Backroom.
> First read `backroom/.agents/skills/django-backroom/SKILL.md` in the installed package.

The agent asks what's missing: who works in it, what each person may not see, which steps things go
through, and what must never happen. Then it builds from the inside out: the models with their
rules, who sees what, the roles, the pages, buttons for each step, a home page for each role, and a command that
fills it with made-up data and an account for each role.

It also has a list of problems that most larger admins run into, each with the pattern for it and
the [example project](../examples/index.md) where it runs:

- several clients or branches in one admin, and rights for a whole branch of a tree,
- content in more levels than inlines can show,
- drafts that someone else reviews, and records that nobody may change once they're signed,
- two people who press the same button at once,
- private uploads, long exports, maps, control rooms, and millions of rows.

You can use the list without an agent, too. It's
[`jobs/start.md`](https://github.com/vvangelovski/django-backroom/blob/main/src/backroom/.agents/skills/django-backroom/jobs/start.md)
in the skill.

## Move a project over

[Install Backroom](moving-over.md#install) in your project's environment, then tell the agent:

> Move our admin to Backroom. First read
> `backroom/.agents/skills/django-backroom/SKILL.md` in the installed package.

If it doesn't find the folder, this prints where `backroom` is:

```console
$ python -c "import backroom; print(backroom.__path__[0])"
```

At the end, the agent says what it changed, which pages are still Django's, and what it didn't
test. Read that before you deploy, and try the untested parts yourself. The skill tells it to ask
before it removes your old templates or adds any extras.

## Check that nothing was lost

> Check that our move to Backroom lost nothing. Use the django-backroom skill.

The skill has a script that opens the list, the forms, the delete page and the history of every
model twice, with Django's pages and with Backroom's: as the superuser, as staff who may only view, as
staff who may add and change, and as staff with no permissions. It compares

- who gets in and who is refused,
- the rows of each list, for its filters, its sort orders and a search,
- which bulk actions are offered,
- with `--save`, what saving an object unchanged does to the database.

You can run it yourself, from the folder with `manage.py`:

```console
$ BACKROOM="$(python -c 'import backroom; print(backroom.__path__[0])')"
$ python "$BACKROOM/.agents/skills/django-backroom/scripts/compare_admins.py" --save

/admin/ (10 of 10 models)
  The same answer: 853 of 853
```

If middleware of yours logs people in by a header or a token, every visitor is the same person to it, and "the
same" says little. Use settings without it for this. For a large admin, name some models at the end of the line,
such as `shop.Order`, and do the rest later.

It takes back what it does to the database. But the project's own code runs, so **use it on a copy of
your data,** and not where saving something sends a message or a payment. Buttons and links that a
template added, and pages of your own, aren't something it can compare. The skill has your agent go
through those one by one.

## Build with it

> Give each open order a button to mark it as shipped. Use the django-backroom skill.

> Add a home page to our admin with this month's sales. Use the django-backroom skill.

> Make the admin look like our website: this logo, this green, this typeface. Use the
> django-backroom skill.

> Let colleagues leave notes under an order without saving it. Use the django-backroom skill.

It has your agent prefer an option to a template, and a promised name to one that may change. What it
builds then has a good chance to survive the next upgrade.

## Upgrade

> Upgrade Backroom and Django to their newest versions. Use the django-backroom skill.

The agent takes one at a time. It goes through the [changelog](../project/changelog.md) of the new
version and looks for every renamed option, class and event in your project, also those that give no
warning. Then it compares the admin with what it did before.

## When something doesn't work

> The script on our order form stopped working after the move. Use the django-backroom skill.

> We'd like to add django-axes. Does it work with our admin? Use the django-backroom skill.

The troubleshooting part has what went wrong in our trials: pages that fail once `DEBUG` is off,
scripts that need jQuery, tests that expect another status, buttons that a package's template had
added.

## Have the agent find it by itself

Then you don't have to name it. Link the skill's folder to where your agent looks for
skills. For Claude Code, that's `.claude/skills` in your project:

```sh
mkdir -p .claude/skills
ln -s "$(python -c 'import backroom; print(backroom.__path__[0])')/.agents/skills/django-backroom" .claude/skills/
```

Several other agents look in `.agents/skills`. The link only works on your computer, so don't
commit it. To share the skill with your team, copy the folder and commit that, and copy it again
when you upgrade.
