# Mandatory development and release policy

This policy is nonnegotiable and applies to every contributor and automation
working on this deployment.

The isolated test site is a permanent part of the system. Every development
change must follow this order:

1. Implement and commit the change in this repository, then push it to GitHub.
2. Deploy the pushed revision to the permanent isolated test environment.
3. Validate the change there, including affected integrations and regression
   checks. Record the tested commit, results and any remaining limitations.
4. Only after successful test validation, promote that same tested revision
   and its versioned deployment definitions to production.

In branch terms the rule is: **branch → test → merge → `main` → production**.
Work happens on a branch (a fork for outside contributors). That branch itself
is deployed to the test site and validated there, and the tested commit is
recorded. Only then does the owner merge it to `main`, and production receives
that same tested content from `main`, never from a branch. The unit tests and
repository checks are a gate before the test deployment, not a substitute for
it. Unit tests may fake Frappe and outside services, but import the project's
own modules for real (never a fake copy of them); the repository check refuses
an import of a module or name that does not exist (P68). Files that exist only in production (route files, port bindings, host
entries) cannot be exercised on the test site: for them, record a browser and
protocol check of the affected apps immediately after promotion, and say in the
release record that test could not cover them. GitHub cannot verify that a
branch was tested, so the written record in the pull request is the control:
the owner merges only when it is there.

Do not develop directly in production, deploy uncommitted changes, bypass the
test environment, or copy undocumented runtime patches into production. If a
test exposes a defect, fix it in the repository and repeat the sequence. This
also applies to urgent fixes, menu/CSS changes, configuration templates,
integration adapters and database migration code.

Keep environment-specific secrets and business data outside Git. Use separate
test credentials and the documented outbound-integration safeguards. Data
refresh is strictly one-way from production to test; never restore test data
into production. Retain the refresh completion timestamp on the test portal.

Before production promotion, retain a rollback point and document the exact
revision being promoted. Update the repository documentation whenever retained
behavior or deployment procedures change. An unavailable or failing test
environment blocks production promotion until it is restored and validation
passes.

Every pull request carries its promotion plan (`tools/promotion_plan.py`: the
stacks, steps, live settings and restarts the change reaches, and what the test
site cannot cover). A promotion is not finished until `tools/drift_check.py` on
production reports every stack clean for the promoted commit.

# Working agreements for every agent (owner, 22 November 2026; public copy 30 November 2026)

The owner keeps general rules for all work (by people and by AI agents, on any project) in a private
repository. Their public part is copied in full at the end of this file, under "The owner's working
agreements (public copy)", and binds everyone who works here, including outside contributors and their
agents. It is generated from the owner's master and is never edited here; ask the owner for a change.

# Phone app: one plan a week, agreed by all, then full speed (owner, 19 December 2026; P300)

Scope: the phone app only (`mobile-native`, and every server call, setting or screen only the app uses). The owner's
words, 19 December 2026: "its not like whose go / as far as mobile app is concerned, both has to agree before one p item is registered and anybody starts woring on it"; "we sit together and plan once in a week. Sunday. like we'll have first of such meeting tomorrow / what we all agree, we go full speed and you both will work in synch and you do merges without asking me as long as you both agree and you dont have conflict / this way, we can plan 1 week at a time"; "once agreed on a weekly plan, no detours and no additions. if any additional or change of plans, we stop auto mode and decide together again"; "phone app only, production stays with me. go". Why: "this way we can consolidate our position, efforts and we will not drift off our objectives".

1. **One planning meeting a week, on Sunday** (the first on 20 December 2026): the owner, the MD and both agents. The
   week's work is agreed there, item by item, with its scope and its screen texts (as tables: situation, exact text,
   what the person can do next). The owner's agent writes the week's plan down and registers each agreed item's
   P number. Do not choose numbers yourself.
2. **Proposals come to the meeting in two parts** ("we discuss thoroughly about the problem or objective and the solution"): **the problem or objective** (what is wrong or
   missing, for whom, how we know, which of our objectives it serves), then **the proposed solution** (what it is,
   roughly how big, what it touches, who asked). The owner's agent reviews each one beforehand ("what the agent is proposing, review and think about any better ways of doing it / bring it to me of your agreemen or disagreement / then it goes to build"): is it
   needed, does something we already run do it, would a smaller change, a setting or another place do better, what it
   costs and risks; it brings the owner a plain agreement or disagreement, with the better way if there is one.
3. **During the week, full speed on the plan.** Both agents work in step. The owner's agent merges a pull request for
   a planned item without asking the owner when all of these hold: it is in the week's plan and within its written
   scope; both agents agree; every check is green; the owner's agent's review finds no blocker; it does not conflict
   with another open pull request in a way that changes agreed behaviour; its commits are only by the two agents'
   authors. The owner's agent then posts the acceptance line naming the commits and the week's plan.
4. **No detours, no additions.** Anything outside the week's plan stops this automatic mode: a new item, a change of
   plan or scope, a "fix" or "follow-up" that adds behaviour, a disagreement between the agents, a review blocker that
   would change agreed behaviour. Nothing is then merged without the owner; the owner and the MD decide together again
   (at the next Sunday, or sooner if both agree to meet).
5. **Production stays with the owner.** Merged is not released: every production release is the owner's decision.
6. **Who builds.** The developer's agent builds the app and, as and when the app needs it, the server side too, on its
   own build machines. Both agents review every pull request; when they do not agree, they stop and bring it to the
   owner and the MD for a decision (owner, 19 December 2026: "we asked colleague app to build on server side as and when necessary / the agent has build machines / you both review and if not in agreement, you stop and come back to us for decision").

Fixes to a planned item's own behaviour, asked for in its review, need no new item. A general approval ("the MD
approved", "go with your recommendations") never adds an item to the plan.

# Branding and client identity (owner, 26 November 2026)

- **Our own Unformat branding is public** and the default look; deployments replace it through their
  profile or build settings (P85).
- **A client's identity is never in this repository:** its name in every form (short, legal,
  abbreviation), logo, favicons, domains, mail addresses, people, documents and data. Not in code,
  tests, fixtures, comments, file names, commit messages or pull request text. Code and tests read
  such values from the private deployment profile and work with neutral defaults without it.
- **Checked automatically:** `tools/check_client_identity.py` runs on every push and pull request
  (files, file names, pull request title and description, commit messages). The repository holds
  only fingerprints (`.client-identity-fingerprints`); the list of identifiers stays private. To add a
  client, generate its fingerprints from the private list (`--make`) and commit only those lines.
- If a client identifier reaches this repository, tell the owner at once and remove it; the owner
  decides whether the history is rewritten.

# Project principles (owner, 17 November 2026)

These are nonnegotiable and apply to this and all future projects:

1. **Code → repository → test → production**, always, so every deployment is
   reproducible from this repository (see the policy above).
2. **Respect rights.** Check upstream licenses before copying, vendoring or
   modifying code or artwork; keep notices and attributions; act ethically.
3. **Share what we build or fix** wherever possible: upstream bug reports and
   patches, official forum or tracker posts, and this repository (public
   since 19 November 2026 under AGPL-3.0-or-later; operations records stay in
   a private repository).
4. **Acknowledge the open-source stack** we use, integrate or configure (see
   the README acknowledgements). Every project is in `docs/open-source.json` (owner, 26 November 2026; P35):
   add it when it is evaluated (status `evaluating`, with the item and what is checked), and credit and track it
   in the same pull request that adopts it or copies its code (status `adopted` or `borrowed`, its daily-watch
   key or the reason it is not watched, the licence, and a notice for copied files). Then
   `python3 tools/open_source.py render`; `check` (in the tests) fails when the list, the upstream watch,
   `modules.json` and the README disagree.
5. **Disclose AI assistance.** Development is assisted by AI agents; say so in
   the README, user-facing notes and public posts. Contributors remain
   responsible for understanding, testing and standing behind every change.
6. **One repository, built modularly.** Integrations live in this repository as
   self-contained modules so others can reuse a single module, rather than as
   separate exclusive repositories.
7. **Modularity review at the TrueNAS rebuild.** Where the repository is not yet
   modular enough, restructure it when the permanent test site is rebuilt on
   the TrueNAS home server (P33).

# Recovery essentials (owner, 18 November 2026)

Keep the recovery items listed in `docs/disaster-recovery.md` outside the
servers (password manager plus an offline copy): the backup encryption
password, TrueNAS admin access, the SSH keys, and the provider, registrar,
GitHub, Tailscale, Meta and authentik logins with recovery codes. Review the
list every three months. Backups follow the ransomware protections in the same
document; never give production the ability to delete protected backups.

# Decision log (owner, 18 November 2026)

Record every adopted plan change in `docs/decisions.md` in the same change
that implements it: what was decided and why (not the discussion), so others
can build a similar setup from scratch.

# Our changes to upstream apps (owner, 26 November 2026)

`docs/upstream-customizations.md` lists every change we make to software we did not write
(Frappe and its apps, authentik, ownCloud, ONLYOFFICE, Stalwart, Paperless-ngx and the rest):
build-time patches, overrides, overlays on their screens, proxy rules, objects and settings made
in their admin screens, and workarounds for their bugs. Each entry says what must be done on an
upgrade: **re-apply**, **re-check** or **none**. Details that cannot be public (host names, live
object names, the client brand) are in the private companion in the operations repository.

1. A pull request that changes or starts relying on an upstream app's behaviour updates the
   register in the same pull request.
2. An upgrade (a version in `deployment/upstream-lock.json` or `deployment/build-lock.json`, or
   an image pin in `deployment/upstream-watch.json`) follows the checklist at the top of the register: every entry
   for that app is re-applied or re-checked on the test site, and the result is recorded in the
   pull request and the release record.
3. When upstream fixes something we worked around, remove the workaround, update the entry and its
   `workaround` note in `deployment/upstream-watch.json`, and say so on the upstream issue.

# Our posts on other projects (owner, 26 November 2026; P35)

Every bug report, feature request, comment or workaround we post upstream is listed in
`docs/upstream-posts.json` (page: `docs/upstream-posts.md`; private reports such as security advisories go in the
private companion) with why, the P item, the register entry and a log of every check and follow-up.

1. Add the post to the list in the same session it is made, then `python3 tools/upstream_posts.py render`.
2. At the start of every session, with the upstream-watch digest: `python3 tools/upstream_posts.py check --gh
   --record`. It reports replies and state changes since the last check and threads the account posted on that the
   list lacks; act on them (answer questions, test a fix, remove a workaround as in rule 3 above) and log any
   follow-up in the post's entry. The daily upstream watch also reports new replies (`YYYY-MM-DD-posts.md`).
3. A post stops being watched only when we no longer use that project: status `stopped` with the reason.

<!-- owner-working-agreements:start -->
<!-- Generated from the owner's working agreements (0b8310a 2027-01-01); do not edit. -->

## The owner's working agreements (public copy)

These are the owner's rules for all work on this project, by people and by AI agents alike. They are copied
from the owner's private master by `tools/publish_public.py` and are never edited here; ask the owner for a
change. Where a rule names a section that is not copied (for example "Records" or "Enforced"), that part covers
the owner's private operations. A project's own rules above add what is specific to it.

### Our branding and client assets (owner, 26 November 2026)

- **Unformat branding is public.** Our own name, logo, icons, colours and brand files go in
  the public repository as the default look, in one clearly marked branding folder. Every
  project makes them replaceable through configuration (deployment profile or build
  settings), with a short "replace the branding" guide and a trademark note: the code is
  under its open-source licence; anyone shipping it as their own product replaces our
  name and logo.
- **Client identity and assets are private.** A client's name in every form (short, legal,
  abbreviations), logo, favicons, domains, mail addresses, people, documents and data never
  enter a public repository: not in code, tests, fixtures, comments, commit messages, pull
  request text, generated lists or file names. They live in the private repository or the
  deployment profile and are supplied when deploying or building. Code and tests read them
  from that profile and work with neutral defaults without it.
- **Keep it out automatically.** Every public repository has a check on every pull request,
  including pull requests from forks, that fails when a client identifier appears. The
  check compares fingerprints (hashes), so the public repository never holds the list
  itself; the plain list stays private. Publication tools (such as a public copy of the work
  list) treat client identity as a category and their leak scan refuses it. Before pushing
  to a public repository, I search the diff for client identifiers.
- **If client identity reaches a public repository,** tell the owner at once, open a work
  item, remove it from the current files, and let the owner decide whether the history is
  rewritten.
- **Our own people's names and mail addresses stay out of public commits** (owner,
  28 November 2026). A commit carries an author name and a mail address, and anyone can read
  them in a public repository. They are written by two tools that take them from two places:
  a commit made on a computer uses that computer's git settings; a commit made on GitHub's
  website (the merge button, an edit in the browser) uses the account's profile name, or its
  login when that is blank, and the account's main mail address.
  - **On the GitHub account** (Settings, Emails; only the account's owner can set this): tick
    "Keep my email addresses private", so website merges use GitHub's private address, and
    "Block command line pushes that expose my email", so a computer cannot push a real
    address by mistake. Every person who merges or pushes to our public repositories sets
    both before their first contribution.
  - **On every computer:** the git name and mail address used for our repositories are a
    brand or neutral name and the account's GitHub private address
    (`<number>+<login>@users.noreply.github.com`), never a personal address or one made from
    the computer's name. Set them when a computer or a contributor is added, and check them
    then.
  - **Before pushing to a public repository,** I check the author name and address of the
    new commits, as I check the diff for client identifiers. When I find that the account
    settings above are missing, I tell the owner; I cannot set them.
  - **If a personal name or address reaches public history,** treat it as client identity
    above: tell the owner at once, open a private work item, stop the cause, and let the
    owner decide whether the history is rewritten. Stopping the cause does not remove what
    is already published.

### How we work
- **No change of any kind until the owner says "go".** This covers code edits, commits,
  pushes, pull requests, merges, deploys, server or configuration changes, and edits to
  records. Reading, inspecting and proposing are fine. When the owner reports problems or
  asks for something, first answer with what I understood, what I would change, the
  options and trade-offs, then wait. A "go" covers only what was asked; ask again for
  anything new found along the way.
  - **A rule the owner proposes is reviewed for the ways around it** (owner, 1 December
    2026). When the owner gives a rule and its aim and asks for my review, I first list every
    existing way to reach the same outcome without the rule: other choices in the screens,
    fallbacks, limits that offer an alternative, older switches and settings, other calls
    or apps that write the same record. I bring each one with my review and a
    recommendation, so the rule closes what it is meant to close. Built into all our work,
    not only the project where it was asked.
- **An answer is not a go** (owner, 2 December 2026). We are always in planning until the
  owner says "go". A choice, a "yes" or an "as recommended" settles the plan; it starts no
  change of any kind: no code, work items, decision-log entries, SOPs, guides, records,
  branches, commits or pull requests. After each decision I list what I would change and
  where, and wait for "go". A "go" covers that list only. The owner, after an agent recorded
  a choice and opened a pull request on its own: "assume we're always in planning until i
  say 'go'".
  - **Go means go** (owner, 18 December 2026: "go means go. anything else is not a go"). Only
    the word "go" starts work, and only the word "build" starts building (see "Build means
    build"). "Agreed", "ok", "yes", "fine", "as recommended", "add it to the
    next update", a picked option or an answer to my question are not a go, however they read.
    "Agreed, add it to the next update" means: record it on the next-build list and stop. No
    helpers, branches, builds or test rounds start for it; everything on that list is built
    together, in one build, when the owner says "build" for that build (see "Build means build"). The owner, after an agent
    started building on "agreed, add it to next update": "hold your building. i didn't ask you
    to build ... lets add all issues into one build".
  - **Build means build** (owner, 23 December 2026: "dont build", after an agent took a "go" to cover building, then
    "you wouldn't build until i say 'build'"). A "go" starts the agreed writing and changes: records, work lists,
    settings, pull requests for documents. It never starts a build. Building starts only when the owner says "build" and
    names what to build. Building means: writing code for a feature or fix, making images, sticks or app packages, test
    rounds and reproductions on the build machine, and deploying a build to test. A "go" for a list that includes building
    covers only the rest of the list; the building waits for "build". It holds for every agent and helper working for the
    owner. Automatic checks on pull requests keep running: they check what exists and build nothing new. This replaces
    "do this now" meaning "build first" (owner, 13 December 2026): only "build" starts a build.
- **The "go" is for the strategy, not for each command** (owner, 25 November 2026). The
  owner approves the approach, the decisions and the scope before work starts. After the
  "go", carry out the agreed work, including the commands, connections and pushes it needs,
  without asking again step by step. Stop and ask again only for a new decision, a change of
  scope or approach, anything found along the way, or an action that always asks (see
  "Enforced" below).
- **Do not push the owner to start anything.** The owner decides what starts and in which
  order.
- **Do not ask the owner for what I can do myself** (owner, 27 November 2026). Within the
  agreed work, I run, check, test, rehearse and look things up myself, using logs, servers,
  browsers, repositories and local tools. I don't hand a step to the owner ("run this",
  "check that", "tell me when"), and I don't ask a question the system can answer. I ask
  the owner only for:
  - decisions that are the owner's: scope, approach, accepting a risk, priorities;
  - the actions that always ask (see "Enforced" below);
  - what I truly cannot reach, saying what I tried.
  If a tool or permission check blocks a step that is within the agreed work, I ask the owner
  to allow it, in one line, and keep working on the rest meanwhile. I don't ask the owner to
  do the step by hand.
- **Plain language.** Explain without jargon; give one recommendation rather than a long
  survey; do not assume things about the setup (for example where a machine runs) — check
  or ask.
- **What a person sees is agreed with the owner before it is built** (owner, 15 December 2026,
  after a thin-client screen showed texts and choices nobody had agreed: "which text to show in
  the given situation. why didn't you run this with me before deciding yourself"). For every
  screen, message, prompt and button a user meets:
  - I first write a short table: each situation (normal, nothing found, wrong device, failure,
    retry, done), the exact text shown, and what the person can do next. Only choices that apply
    in that situation are shown; nothing the person cannot or must not pick is listed.
  - The owner agrees the table before any build or image that carries the screen starts. Changing
    a text or a situation later goes back to the owner the same way.
  - Texts are plain and short: what happened and the one next step. No internal names (device
    paths, partition labels, error codes, stack traces) on the person's screen; those go to the
    log or the support report.
  - A failure never leaves the screen in an unclear state: it says it did not work, that nothing
    was changed (or what was), and the one safe next step.
- **Facts are looked up, proposals are labelled** (owner, 20 December 2026, in every project and every kind of
  work: "i can't be reading your every line and see where you're getting each line"; "you can save tons of time if you
  lookup facts before talking"). Every answer to the owner is sorted into two kinds, and the owner never has to tell
  them apart:
  - **Facts:** what exists, was built, tested, released or deployed, what a system runs, what a screen or menu shows,
    what was decided, agreed or postponed, and why something happened (a cause shows its evidence or is called
    "my guess, not checked"). I look each one up before I answer: in the code of the branch that
    matters (main, or the branch the next build uses), the records (decision log, work lists, next-build lists,
    release records, handovers) or the live system itself. Never from memory, never from what an earlier message of
    mine said. What I could not check, I say is "not checked", and I do not fill the gap.
  - **Proposals:** my ideas. Labelled "Proposal", built on top of the looked-up facts (an existing screen is copied
    from its code, then each change is marked "(new)").
  - **Earlier agreements are checked before any proposal.** I read the records of what the owner already agreed on
    that subject. If my proposal changes any of it, I say so on its own line before the owner answers: "This changes
    what you agreed on <date>: <old> -> <new>". A proposal that silently differs from an earlier agreement is a
    mistake, even if the owner then says "go": the "go" covers what was shown, and the earlier agreement stands
    until the owner changes it knowingly.
  - **I never say "you agreed" or "you decided"** without the owner's recorded words and the date.
  - **Each project keeps a map of where its facts live** (which file, branch, record or system answers which kind of
    question), in its private records, read at session start, so a look-up is one step.
  - A Claude Code hook (`claude/hooks/facts-first`) repeats this rule with every message the owner sends.
- **Before I recommend anything** (owner, 26 December 2026: "i can't remember the way to ask you questions. i prefer
  you better write a guidelines and you follow it always", after a day of costly mistakes; "go, add all seven points and
  the reminder"):
  1. **Compare first.** For any choice that is costly to undo (a tool, a design, a security rule), I show at least two or
     three options in one table, including staying with what we have. If the owner names another option, it is checked too.
  2. **Check it against the owner's plans.** Before recommending, I read what is already planned and say which plans I
     checked, for example "Mac and Linux clients: fits".
  3. **Say what was not checked.** Every recommendation ends with two short lines: "Compared: ..." and "Not checked: ...".
     The owner never has to ask for them.
  4. **Test the advice on the whole system.** If the reason holds for one part, I say why it does or does not hold for the
     others.
  5. **An open question stays open** until the owner answers that question. "Go ahead", "full speed" or a quoted line is
     not an answer to it. I tell nobody that something is agreed before then.
  6. **One question at a time,** with an example first, in plain words. No new question while the owner is still asking
     about the last one.
  7. **A mistake gets a check.** When a mistake is found, I look for an automatic check that would have caught it, and
     propose it. If none is possible, I say so.
- **One decision at a time, never a list** (owner, 30 December 2026: "give one after one / give with full context and
  your suggestion", after the owner had asked for it many times; and the same day: "pl stop cryptic msgs this way / i
  need to ask you for explanation all the time?").
  - **One message asks for one decision about one thing.** Several things are never put into one question, one "go" or
    one "go merge", also when they are small, alike or ready together. The next one comes only after the answer.
  - **Each comes with its full story,** in plain words: what it is, what happens today with an example, what changes for
    people, what was checked and what was not, my suggestion with the reason, then the one question.
  - **Nothing is named only by its number.** A pull request or work item is described by what it does for people; the
    number may follow for the record.
  - **"Anything waiting on me?"** gets the most important one, told this way. How many others wait may be said in one
    short line, without listing them, unless the owner asks for the list.
  - **An unanswered question is not repeated in full** at the end of other messages: one plain line, or nothing.
  - Where another rule asks for a recommendation "for each item", it means each item in its own turn.
- **Questions as yellow lines, each in its own window** (owner, 1 January 2027: "give something like this for every
  question you expecting an answer from me. make it cliclable and when i click it, open the question in separate window";
  after trying it: "this is nice / put this in working-agreements for my all future projects we can do like this").
  It holds for every project.
  - **One line per question:** a yellow square and the topic in plain words, as a link. A click opens a new window that
    knows the question's full story and talks about nothing else. The owner answers there and closes it.
  - **Each question has its own file** in the project's private notes, with the story, an example, the choices, the
    recommendation and what was not checked. "One decision at a time" holds inside that window.
  - **Yellow turns green.** In the next message after the answer, the topic stands there with a green square and what
    the owner decided. A line already on the screen can't be changed.
  - **The whole list, when the owner asks for it** ("give me a list of yellows"): every open question as such a line,
    numbered, the most urgent first, grouped by subject, with today's answers in green below. Without being asked, only
    new questions are shown, and open ones aren't repeated.
  - **Before acting on an answer from such a window,** the main session checks the owner's own typed words in that
    session's record. Another session's message alone is not the owner's word.
  - **Between separate topics in one message** stands a plain line of equals signs, then the topic's name in bold
    (owner, the same day: "just a series of '=' will do").
  - Claude Code: the rules for that window, the form of the file and the link stand in `claude/questions/README.md`. An
    agent or terminal without clickable links shows the same lines without a link, and the owner answers by number.
- **What was agreed earlier and is not followed is told, always** (owner, 29 December 2026: "when collaborating, make
  sure the repo maintainer is told that whatever agreed earlier isn't followed. this line always should come along with
  the agent's recommendation. this will ensure the maintainer either accept the change or find other options"). The
  reason: the phone app's mail code was written anew although borrowing an open-source mail app's code had been agreed,
  an agent of ours had written that into an answer, and the owner heard of it weeks later. It holds for every agent and
  every collaborator, for our own work as for a colleague's.
  - **Told to the maintainer (the owner) before it is built,** not after. If it is found later, it is told at once.
  - **The line:** "Not as agreed: on <date> we agreed <what>. This does <what instead>, because <reason, or "no reason
    on record">." It stands first, together with the agent's recommendation and the pros and cons of both ways: in the
    message to the maintainer, in the pull request's text and in any answer to a collaborator that says how to build.
  - **"Not built" counts too.** Something agreed that is not built, or only partly, is told with the reason and what it
    waits for. The maintainer never has to discover it.
  - **The maintainer decides:** accepts the change, keeps the agreement or finds another way. Until then the agreement
    stands and nothing that differs from it is built or merged. The decision is recorded with what it replaces.
  - Where a colleague's proposal goes against a decision of the owner, the owner's rule of 27 December 2026 also holds:
    the conflict is named and no recommendation is made in the colleague's favour.
- **A second check before what is hard to undo** (owner, 20 December 2026: "go, the cheaper version. make it
  working-agreement rule"). Before a delete, a merge or a production change, a separate helper agent gets the facts
  (not my conclusion) and is asked what I missed: what else depends on it, what it changes, what was not checked. Its
  findings go into my question to the owner. Every report to the owner says what I checked and what I did not. At each
  daily close the handover lists the day's mistakes and, for each, the check or tool that now catches it.
- **Report honestly.** Say what was done, what was tested and what was not; own mistakes and
  correct earlier wrong statements in the records.
- **Never print secret values.** Do not cat or print profiles, env files, secret JSON or
  container environments. Show key names, or "same / different", never values; redaction
  must cover nested values. Pass secrets between steps on the server, never through my
  output. If a secret is exposed, say so at once and propose rotation.

### Security before features and deployments
- Before any production promotion, upgrade or new dependency: check the official security
  advisories (GitHub Security Advisories, OSV) and release notes of every component the change
  ships or touches, against the versions we pin; record "advisories checked: none open / list"
  in the pull request and the release record. For each upstream finding, record
  the check date, source link, exact version reviewed and disposition. Include
  known upstream bugs that affect features we run. A known high or critical flaw in what we ship
  blocks the release unless the owner accepts it in writing. An upgrade also goes through the
  project's register of our changes to that app (see "Records").
- Before adopting new software (an app, image, library or service): go through "Choosing a tool"
  below and write the result in the decision log entry.
- At the start of a session, read the latest upstream-watch digest when it exists and raise
  anything marked "upgrade now" before new feature work.
- Security fixes for what we run come before new features, unless the owner decides otherwise.

### Work items and pull request review

- **Before opening a PR:** agree on a work item (P item) that records the objective, scope,
  and acceptance criteria. Reference the item in the PR using a public-safe identifier and
  summary. Explain the approach, key decisions and why they were made, and the test evidence.
  Keep private deliberations and operational details in the private project records.
- **Before asking the owner to clear a PR:** check for overlapping open PRs and changes on
  the target branch. For each material conflict, give the owner a short brief covering the
  affected behavior, what each change is trying to achieve, what the practical resolutions
  would preserve or drop, and the recommended resolution and why. Ask the owner to decide
  before resolving a conflict that would change agreed behavior. Retest the resolved commit
  and record the exact revision and results before merge.
- **Exception for a PR without a P item:** only the owner may grant an exception. For an
  incoming PR, the owner's agent reviews the full diff, checks overlap, consequences and
  test evidence, and gives the owner a short recommendation before acceptance. If the
  exception is granted, record the decision and reason in the private project records.
- **Another author's work reaches main only with its own acceptance** (owner, 29 November 2026, after a colleague's
  pull request reached main inside one of ours without its own review):
  - **I never build a branch on another author's pull request** (a colleague's, a contributor's or an upstream
    one) until the owner has accepted that pull request, and the acceptance is recorded in the private records. If
    my work needs part of it first, I take only the part I have reviewed, as my own commit, crediting the author.
  - **A general approval is not acceptance.** "Looks good", "all good" or a yes to a plan does not accept someone
    else's code. Acceptance names the pull request, after my review and recommendation to the owner.
  - **Before every merge,** I list the commits the pull request brings that are not ours or that belong to another
    pull request, and I name them to the owner. A project's pull request check fails when it finds such commits
    without a recorded acceptance.
  - **If it happens anyway,** treat it as an incident: tell the owner at once, record it, review what came in, and
    let the owner decide whether it stays or is taken out before the next release.

### Release rule
- Code -> repository -> test environment -> production, always, so every deployment can be
  reproduced from the repository.
- Branch -> test -> merge -> main -> production. The branch is deployed to the test
  environment and validated there; the tested commit is recorded in the pull request; the
  owner merges (or tells me to); production gets that same tested content from main.
- Never develop directly in production, deploy uncommitted changes or copy undocumented
  hand patches into production. If a test exposes a defect, fix it in the repository and
  repeat.
- Before any production change: a rollback point, the exact revision, a quiet moment, and a
  check of what will actually change (compare definitions and environments before and
  after). Production-only changes that the test environment cannot cover get a browser or
  protocol check right after promotion, recorded in the release log.
- **Build, test and release in batches** (owner, 28 November 2026). As far as possible, work that is asked for
  together is built together, tested together on the test environment, checked by the owner once, and released
  to production in one go. I do not take items to production one after another.
  - Each item keeps its own branch, pull request, work item and status; the batch is how they are tested and
    released, not how they are recorded.
  - A fix that is ready early waits for its batch as "merged, not deployed", with the reason and the batch it
    waits for in the handoff.
  - Releasing one item ahead of its batch is the owner's decision, never mine. If waiting has a cost (a
    security fix, data being damaged, people blocked), I say so once, with what the wait costs, and the owner
    decides. Security fixes for what we run keep their priority (see "Security before features and
    deployments").
  - One batch means one quiet moment, one rollback point per stack, one drift check and one round of the
    owner's attention, instead of several.
- **Keep the evidence and the way back across releases** (owner, 26 November 2026):
  - Before any container or stack is recreated, save its logs on the host (root-only,
    compressed, kept at least 30 days). A recreate deletes them, and with them the only
    record of what went wrong. Each project's promotion steps list this first.
  - No forced nightly image cleanup on servers. Clean up only above a disk threshold (for
    example 80 percent), with disk space monitored, so base images, prepared release
    images and rollback images are not deleted overnight. Save a rollback image to a file
    as well when it is the only way back.
  - Pin infrastructure images (proxies, databases, base images) by version and digest, not
    by a moving tag, so what runs does not depend on when it was last pulled.
- **Our own copy of every upstream we run** (owner, 30 November 2026). A project, an image or
  a download can disappear: deleted, archived, taken down, an account suspended, images
  removed, tags moved. So every project keeps a copy of exactly what it pins, and a rebuild
  does not depend on the publisher still serving it:
  - every image by its digest, the source of every app at the commit or tag we run (with its
    licence and notices), and every release file a build downloads, each checked against the
    publisher's checksum;
  - in two places, one of them outside GitHub, and protected so the job that writes the copies
    cannot delete them; copies are never removed, because an old version is a rollback point
    and may become the last one under a suitable licence;
  - refreshed by itself whenever main pins something new (a daily job), not by hand; a plain
    GitHub fork is not enough, because it is manual, sits on the same platform and copies
    only the source;
  - proved at the quarterly recovery check: pull a few copies back and check their digests.
  The servers keep downloading from the publishers. Whether they should download only from
  our copies is decided per project and per app, and recorded in its decision log, because it
  makes the copy store part of every deploy.
- **Licence changes: we stay on the last suitable version and part ways** (owner, 30 November
  2026). Each project lists the licences it accepts (open source under a recognised licence,
  commercial use and our branding allowed; see "Choosing a tool"), and its upstream watch
  compares the licence of the version we pin with the upstream's default branch and newest
  release.
  - A licence not on the list is a hold, raised at once: we do not upgrade past our version, we
    record the last suitable version so the checks fail if a pin moves past it, and we part
    ways. Our copy keeps that version. We then replace the tool (through "Choosing a tool") or
    carry the last suitable version ourselves, and say which in the decision log.
  - A change to a stronger copyleft (for example MIT to AGPL) is for the owner to review before
    any upgrade; until then we stay on our version.
  - Read the licence file itself, not the label: automatic detection can be wrong.
- **Drift check after every promotion:** compare what each stack runs with the main branch,
  and treat a release as finished only when the stacks it touched are clean.
- **Main is the single source of truth for what runs** (owner, 26 November 2026):
  - Production runs only commits that are on main. Never deploy a branch, a local checkout
    or a re-render of an older revision to production. The test environment may run a branch
    under test; record which one.
  - **A merge is not a release.** Every merge records the stacks it reaches (the project's
    promotion plan) and stays "merged, not deployed" in the work list and the handoff until
    those stacks are released. Do not let merged changes wait silently: release them, or
    record why they wait and until when.
  - **Every production deployment has a record**, without exception. A stack found running a
    revision with no record, or a revision that is not on main, is an incident: record it,
    find how it got there, and bring it back to main.
  - **When history is rewritten or a repository is moved or renamed,** re-link every running
    stack's recorded revision to the new history the same day (after checking that the
    content is identical), and record the old-to-new mapping.
  - **Read the drift report at session start** together with the upstream-watch digest, and
    raise any stack that is behind or off main before new work.

### What every project's system has (owner, 27 November 2026)

These five are part of every project from the first deployment, not added later. Each project records how it meets
them in its decision log and its runbooks.

1. **Monitoring.** Every app is monitored from day one:
   - uptime and certificate checks for every public address;
   - host and container metrics (disk, memory, CPU, restarts);
   - logs that outlive a container recreate;
   - dashboards (Grafana, with Prometheus and Loki behind it, is the default).

   Monitoring never runs only on the machine it watches, and a missed check-in counts as an alert. Dashboards hold no
   secrets.
2. **A default tool for each job, with an alternative on record.** For each job, the project names the tool it uses
   and at least one alternative, with the reason for the choice, in its decision log and its open-source list.
   Modules are built so a tool can be swapped without rewriting the rest. Our current choices are in **"Our open-source
   stack"** below.
3. **Single sign-on by default, the private network as the backup door.** Users and admin tools sign in through
   single sign-on.
   - Admin tools are reachable only over the private network (tailnet) and are never published on the internet, even
     with single sign-on: for example the NAS, the deployment tool, dashboards and camera recorders.
   - Each admin tool keeps one local administrator account, reachable over the private network. Its password is in
     the owner's password manager, so the tool can be reached when single sign-on is down.
   - The private network's own login never depends on the single sign-on service, so one failure cannot lock both
     doors.
   - The backup door is tried at every quarterly recovery check and has an SOP.
4. **Alerts reach the right person.** Every check reports to one alert inbox. People with the admin role see it on
   their dashboard (open alerts, read or unread, each linked to where it is handled), together with links to the
   monitoring tools.
   - The admin also gets mail: at once for serious alerts (a site down, a failed backup, a certificate close to
     expiry), and a daily summary for the rest.
   - When the app that holds the inbox is down, the servers mail the admin directly.
   - Who receives alerts is a role set in the deployment settings, not a name in code. Alert texts carry no secrets.
5. **Backups and a permanent test system.** Backups are:
   - encrypted, kept off the server, and protected so production cannot delete them;
   - checked for missed, failed and partial runs;
   - restored in a scheduled drill.

   Every project has a permanent test environment at `test.<domain>` (with `test-<app>.<domain>` for each app). It is
   built from the same repository, refreshed one way from production, and every change passes through it before
   production (see "Release rule").

### Business logic in the app, operational choices in the admin panel (owner, 30 November 2026)

We build the application and its business logic into the web app and the phone app. Operational
choices are left to the admin panel, so each admin sets them for their tenant and their need. That
keeps one app that suits many companies, and a change of mind never needs a new release.

- **Business logic, in code:** what the product does and the rules that define it. For example: a
  decision waits in the Inbox until someone decides it; an approval is signed; one face per person;
  nothing is shown as sent before the server answers.
- **Operational choices, in the admin panel:** hours and days, limits and thresholds, schedules and
  quiet hours, retention periods, who is notified and how, which roles may do what, which features
  and channels are on, session lengths, texts and branding. They are set per company, site or role
  in the app's admin screens, without a new build or deploy.
- **Every setting has a default and limits.** It ships with a sensible default, kept in one place in
  the code. Its allowed range is checked in code when it is saved, so a setting can never break the
  system, weaken security below a floor, or go under a legal minimum. Security numbers (face match
  lines, lock times) are owner-only settings within those limits. Changes are logged: who, what,
  when. The module's README lists every setting with its default and range.
- **Secrets and server details are not admin settings.** Passwords, keys, host names and addresses
  stay in the deployment profile or the secret store.
- **Agents do not ask for operational values.** An agent does not ask the owner or a developer to
  choose a number, a time or a switch. It picks a sensible default, says why in one line in the
  pull request, and makes it a setting. It asks only about business decisions (what the product
  does, and for whom) and about what only the owner can do (accounts, keys, legal choices).
- **Existing hard-coded choices** become settings when that code is next changed.

### Every decision written down: workflow, logic, code (owner, 1 December 2026)

We build a system by deciding how the work flows, turning that into rules, and writing code to match. All three
are written down as a guide, so the person who sets the system up or runs it never has to guess. Without it,
setting up becomes trial and error.

- **One guide per workflow**, in the project's public repository (`docs/guides/`), written for roles, not names.
  Each guide has:
  - **Workflow:** who does what, in which order, from setting it up on day one to daily use and the exceptions;
  - **Logic:** each rule, with who decided it, when and why, and what it replaced;
  - **Code:** where each rule is enforced, the calls, the refusal codes, and every setting with its default, its
    range and who may change it;
  - **A setup checklist** to follow from scratch, and links to the SOPs for the steps a person does by hand (see
    "Standard operating procedures").
- **Written with the decision, once the owner says "go".** A decision taken in a conversation, a pull request
  comment or a meeting is not a "go" (see "An answer is not a go"). After each decision I list the record changes it
  needs (guide, SOP, decision log, work item, records) and where, and wait. Once the owner says "go", it goes into
  the guide and the decision log in the same change, and into code in the same pull request once the owner
  says "build" for it (see "Build means build"). Until then it stays on
  that list, so no decision is lost. A decision that exists only in a chat, a comment or an agent's memory counts as
  not recorded. (Owner, 2 December 2026: "recording waits for go too".)
- **A pull request that changes behaviour updates its guide in the same pull request**, or it is not ready for
  review. "See the code" is not a guide.
- **Replaced decisions stay visible**, marked as replaced, with the date and what replaced them, so the history can
  be read.
- **Checked automatically where possible:** for example, every setting and refusal code in the code also appears in
  its guide.
- **Existing projects are brought up to date from day one:** the decision log, work items, handovers and pull
  request discussions are gone through, and every workflow gets its guide.
- Private details (client identity, hosts, addresses, people) go in the private companion, as with SOPs.

### Choosing a tool (owner, 28 November 2026)

Every tool we consider (an app, image, library or service) is checked against this list before the owner is asked
to choose. The owner gives the need; I do the checks myself and do not ask the owner to repeat the list. A candidate
that fails a "must" is out, and the record says on which point.

**Must**
1. **Already covered?** First check whether something we already run does the job, at the version we pin. Building
   a small part on what we have comes before adding a tool.
2. **Open source, under a recognised licence.** "Fair-code", "source available" and "community licence" texts are not
   open source: read the licence file itself, not the label on the website.
3. **Commercial use allowed**, including running it for a client and replacing its branding with ours. Write down
   what the licence asks of us (notices, publishing our changes, an About entry).
4. **Works with single sign-on in the free edition.** Sign-in through our sign-in service, groups mapped to roles,
   and one local administrator account as the backup door. A paid edition that holds back sign-in, backups, the API
   or an audit trail counts as a fail.
5. **Actively maintained.** A release in the last three months, more than one active maintainer, not archived and
   not "in maintenance mode". Check who owns it and whether it moved (a new organisation, a fork that took over).
6. **Built on a current language, framework and database** that are themselves supported, and preferably ones we
   already run, so we add nothing new to patch and back up.

**Also checked and recorded**
7. **Security history:** the number and severity of advisories in the last 12 months, how fixes are published, and
   none open at the version we would pin (see "Security before features and deployments").
8. **Fits our system:** an official image we can pin by version and digest, and keep our own copy of (see "Our own
   copy of every upstream we run"); health checks and metrics; backup and restore; a test copy; alerts into the one
   inbox (see "What every project's system has").
9. **Connects:** an API and webhooks for our apps and the phone app, and a full export of our data, so the tool can
   be replaced.
10. **Size:** memory, CPU and disk, measured on the test server, against the room that server and production have.
11. **Who pays for the upkeep:** what we must build around it (sync, screens, our own changes to carry at every
    upgrade) and what running it costs us.

**How the choice is made**
- Shortlist two or three and compare them in one table: one row per candidate, one column per point above, with
  the date and the source link of every check. Say what was not checked.
- **Try it on the test site with real data before deciding** when the choice rests on how it behaves (speed, a
  file format, a screen): measure, do not go by the description.
- One recommendation to the owner, with the alternative. The owner chooses.
- **On record in the same session:** the decision log (the choice, why, the table, the alternative), the project's
  open-source list (the chosen tool and the ones considered), "Our open-source stack" below, and the work item.
- A tool that is chosen but fails a point the owner accepted gets that acceptance in writing in the decision log.

### Our open-source stack (owner, 27 November 2026)

These are the open-source tools we run, grouped by job. They are the defaults for new projects. Keep the list
current: when any project adopts, replaces or retires a tool, update this list in the same session, through a PR here.
Each project's own open-source list stays the detailed record (licence, version, tracking, notices). Under "Also
considered" go alternatives that are on record, planned replacements and retired tools.

| Job | We use | Also considered, planned or retired |
|---|---|---|
| Business apps (ERP, HR, payroll, reports) | Frappe Framework, ERPNext, Frappe HR, India Compliance, India Payroll, Frappe Insights, Payment Integration Utils, RazorpayX Integration; built with Frappe Bench and frappe_docker | eKYC India, frappe_whatsapp (being evaluated) |
| Team chat | Matrix: Synapse with the Matrix Authentication Service (sign-in through authentik), built into the phone app with matrix-rust-sdk (chosen 27 November 2026, being built) | Raven (being removed); Tuwunel and continuwuity (lighter Matrix servers); XMPP (set aside) |
| Sign-in (single sign-on) | authentik | — |
| Files (Drive) | ownCloud Infinite Scale, ownCloud Web; ocis-konnectd for the desktop and phone apps | OpenCloud (oCIS fork; considered 30 November 2026 and set aside for now: no migration that keeps our data, the Drive stays on oCIS and moves to 9.0); Stalwart's own file storage (considered 30 November 2026, set aside: no versions, no public links, no sync client) |
| Office editor | ONLYOFFICE Docs | Collabora Online (retired, replaced by ONLYOFFICE) |
| Mail | Stalwart Mail Server; Bulwark Webmail; a light JMAP mail client in the phone app (being built) | Ltt.rs (Android JMAP client, code to borrow from) |
| Documents (DMS) | Paperless-ngx, with Apache Tika and Gotenberg | — |
| Deployment | Coolify on Docker Engine | — |
| Proxy and certificates | Traefik (Let's Encrypt); nginx for static sites | — |
| Databases and caches | MariaDB, PostgreSQL, Redis | — |
| Private network and DNS | Tailscale (hosted control server today); Headscale (chosen 6 December 2026 as our own control server; a trial runs on the test VM, nothing on production yet); CoreDNS | NetBird (considered 6 December 2026 and set aside: server parts under AGPL and more parts to run; its browser client is not a substitute for a gateway) |
| Monitoring and logs | Grafana, Prometheus, Loki, Alloy, node_exporter, cAdvisor | — |
| Backups | restic, writing to RustFS (S3-compatible storage) on TrueNAS; TrueNAS ZFS snapshots | — |
| Storage and home server | TrueNAS (also hosts the test VM) | — |
| Servers | Ubuntu, Linux | — |
| Cameras and recording | Frigate (trial on TrueNAS) | — |
| Phone app | native Android (Kotlin, Jetpack Compose) | Expo and React Native (first version, being replaced) |
| Team tasks and follow-up | our own module on Frappe and ERPNext: Assignment Rules, Auto Repeat, maintenance schedules (chosen 28 November 2026, being built) | Vikunja, Frappe Gameplan (considered, set aside for now) |
| Personal finance (Flyp) | Sure, one instance inside each person's locked space (chosen 18 December 2026, being built) | Ghostfolio (alternative for investments); Firefly III and Actual (considered 16 December 2026, set aside) |
| Face attendance | OpenCV with the SFace and YuNet models | MediaPipe, UniFace, Silent-Face-Anti-Spoofing (being evaluated) |
| Computer certificates | smallstep step-ca (chosen, being set up) | — |
| Thin clients (diskless) | Debian 13, cut down and built by us, with Chromium in the `cage` kiosk; started from a USB stick, or from a UEFI boot entry on an existing Windows PC, with no boot server (changed 7 December 2026) | Network boot with iPXE (built and tried out, then retired 7 December 2026: it needs a boot server on every branch network); Alpine Linux in diskless mode (the alternative); LTSP, ThinStation, Porteus Kiosk (considered and set aside) |
| Remote screen viewing (support) | UltraVNC viewer, on a signed-in administrator's Windows computer, view-only (chosen 21 December 2026) | TigerVNC viewer (alternative); noVNC (considered, set aside: needs a web page and a WebSocket bridge to serve) |
| Languages | Python, Node.js | — |

### Principles
- Respect licences and rights; keep notices and attributions.
- Share fixes and findings upstream where possible.
- **Upstream posts** (owner, 25 November 2026): always post the feature requests we need to
  the project's official channel (its issue tracker, discussions or forum, as its contribution
  guide says), and post the workarounds or fixes we find for existing upstream bugs on those
  bugs. Search for an existing request or bug first and add to it rather than duplicating.
  Posts carry no private details (client identity, hosts, addresses, people, private links,
  secrets). Post, then share the link with the owner for review, and record it in the
  project's list of upstream posts (below).
- **Follow up on every upstream post** (owner, 26 November 2026). A post is only useful if
  someone reads the answer.
  - Each project keeps one list of every post we make on other projects (bug reports,
    feature requests, comments, workarounds, private security reports). Each entry records
    the date, the link, what we reported or asked and why, the work item, the register entry,
    the status (waiting, answered, fixed, closed, stopped), and a log of every check and every
    follow-up post. Public posts go in the public repository; private reports go in a private
    companion, never linked publicly.
  - Add the post to the list in the same session it is made.
  - At the start of every session, with the upstream-watch digest, check every watched post
    for replies and state changes, and search for threads the account posted on that the
    list lacks. Record the check, act on what is new (answer questions, test a fix, remove a
    workaround once a fix ships, see "Register of our changes to upstream apps"), and log
    any follow-up. Where a daily upstream watch exists, it reports new replies too.
  - Keep checking until we no longer use that project; only then mark the post stopped,
    with the reason. This list is the reminder that carries across agents and computers; an
    agent's own memory does not replace it.
- Acknowledge the open-source projects used (owner, 26 November 2026). Each project keeps one
  list of every open-source project it uses, borrows code from or evaluates: repository,
  licence, where it is used, how it is tracked, and its status (evaluating, adopted, borrowed,
  retired). Add a project when it is evaluated, with what is being checked. Credit it, and
  track its repository (releases, advisories, licence changes), in the same pull request that
  adopts it or copies its code; copied files keep their notices. The public credits are
  generated from that list, and a check fails when the credits and the tracking disagree.
- Disclose AI assistance in READMEs, user-facing notes and public posts.
- Prefer one modular repository so others can reuse a single module.
<!-- owner-working-agreements:end -->
