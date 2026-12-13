# Naming a public project

public-first OSS では、repository protection より前に product name / repository name を決める。名前が弱いまま public 化すると、README、package name、issue URL、search result、community mention のすべてに影響する。

### Naming Criteria

| Criterion | Prefer | Avoid |
|---|---|---|
| Shape | lowercase one-word name, roughly 5-8 chars | long sentence-like names, unnecessary hyphens |
| Memorability | pronounceable, easy to say aloud, visually distinct | vowel-stripped strings that require spelling every time |
| OSS fit | usable as repo, package, CLI command, org/project brand | names that only work as a marketing title |
| Meaning | enough semantic room to grow; faint product signal is OK | over-literal descriptions like `ai-video-agent-platform` |
| Searchability | exact-name search is sparse enough to own | generic words, hot AI terms, crowded framework terms |
| Confusion risk | low resemblance to large platforms or trademarks | `tube`, `youtube`, `tiktok`, `gpt`, or close variants |
| Future scope | can survive feature pivots within the same product idea | names tied to one implementation detail or provider |

### Naming Workflow

1. Capture the current project name and whether it can still be renamed.
2. Honor the requested tone and name constraints. Avoid a rename outside the requested scope.
3. Generate candidates that can work as product name, repository name, package name, and CLI name.
4. Filter out names that are too close to major platforms, too generic, too AI-trend dependent, or hard to pronounce.
5. Before adoption, check current collisions:
   - GitHub exact and close repository names
   - npm package exact match, if JavaScript/TypeScript may be used
   - PyPI package exact match, if Python may be used
   - basic web search
   - domain availability when the project needs a public site
6. Do not make legal or trademark safety claims. Record that trademark review is separate if the project becomes more than experimental OSS.
7. Once approved, rename public-facing docs and repository references before heavy hardening work.

Good one-word OSS names often behave like `ccusage` or `kanary`: compact, memorable, package-friendly, and not forced to explain the whole system.
