# Review of the server side (Astra, reading `main` at 9d9968b to aacd5cd)

Written down by the main agent from the reviewer's messages; each finding had a failing test. The fixes and their checks are in the commits that name the rule.

| Rule | What was wrong |
| --- | --- |
| C4 | A queued `rm f; mkdir f` replaced a young `f` that someone else had just edited. |
| C2, C9 | Two clients add to an old file, then one of them overwrites it in the same push: the overwrite started from a version the server never had, and lost. |
| C3 | `f` became `g`, and 11 seconds later `h`: a late `f` → `a` still moved it, because only the latest move was looked at. |
| A6 | Revoking access ended a promise to keep a pack before the client had sent again. |
| B11, A12 | 1,000 files with 200 adding clients each, one `chmod`: news of 201,000 items, which no client accepts, and cleaning the history then failed for good. |
| A8 | A push that lost against another kept its whole credit; nine of them used it up. |
| A9 | A temporary file that was written and moved late over an edited file: its content went nowhere. |
| A10 | Two late writes among 33 additions broke the chain of versions. A folder with 100,000 files couldn't be brought back. |
| B10 | After going back to revision 1, revision 2 of a file answered as revision 1. |
| A12, F5 | Connected clients never heard that the history reaches less far back. |
| H4 | A full page of upload slots that were still valid set the alarm to now, again and again. Each cleaning read every client there ever was. |
| (helper) | Copying a database that doesn't exist reported success and emptied the target. |

Found right: the WebAssembly boundary (`pkg/cloud`), signing (`pkg/s3`), the order of transaction and sending in `worker/`.
