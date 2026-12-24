# Working with a coding agent

A coding agent can move your project over, or build new pages with Backroom. Agents haven't seen
Backroom, though, and guess its options from other admin packages. So the package brings a skill:
a short file that tells an agent

- **how to move a project over,** step by step, starting with a list of what your project changed
  in Django's admin,
- **what usually goes wrong,** and what to do about it,
- **how to compare** the result with Django's admin, as people with many and with few permissions,
- **what to read** for which job. This documentation is in the package too, for the version
  you installed.

In our trials, agents that had only this skill to go by moved nine open source projects. What
they stumbled over went back into the skill and these pages.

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

## Build with it

The same skill covers Backroom's own options. For example:

> Give each open order a button to mark it as shipped. Use the django-backroom skill.

> Add a home page to our admin with this month's sales. Use the django-backroom skill.

## Have the agent find it by itself

Then you don't have to name the file. Link the skill's folder to where your agent looks for
skills. For Claude Code, that's `.claude/skills` in your project:

```sh
mkdir -p .claude/skills
ln -s "$(python -c 'import backroom; print(backroom.__path__[0])')/.agents/skills/django-backroom" .claude/skills/
```

Several other agents look in `.agents/skills`. The link only works on your computer, so don't
commit it. To share the skill with your team, copy the folder and commit that, and copy it again
when you upgrade.
