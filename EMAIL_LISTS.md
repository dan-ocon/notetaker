# Conservation email lists

## Searched automatically (public archives)

| List | Covers |
|---|---|
| MARMAM | Marine mammals |
| Muba_us, University of Seville | Biology in Spain; forwards posts from the AEET (Spanish ecology society) list |
| GEP-Ed | Environmental politics and policy |
| LSU renewable natural resources jobs | Wildlife, fisheries and forestry, mostly US South |
| EvolDir graduate positions | Evolution and ecology |

## Worth subscribing to

These have no public archive the program can search. Subscribe yourself, then let the program read them (below).
The addresses come from the linked pages; check there if a sign-up fails.

| List | Covers | How to join |
|---|---|---|
| ECOLOG-L | Ecology, the largest | [Ecological Society of America](https://esa.org/membership/ecolog/) |
| TWS-L | Wildlife | Email `listserv@listserv.vt.edu` with `subscribe tws-l Firstname Lastname` ([source](https://www.mtu.edu/forest/about/employment/lists-databases/)) |
| wildlife-jobs | Wildlife conservation jobs | [University of Illinois](https://lists.illinois.edu/lists/info/wildlife-jobs) |
| eecb_jobs | Ecology, evolution, conservation, natural resources | [San Francisco State](https://lists.sfsu.edu/sympa/info/eecb_jobs) |
| CTURTLE | Sea turtles | Email `listserv@lists.ufl.edu` with `SUBSCRIBE CTURTLE Firstname Lastname` ([source](https://accstr.ufl.edu/resources/cturtle/)) |
| Coral-List | Coral reefs | [NOAA](https://coral.aoml.noaa.gov/mailman/listinfo/coral-list) |
| AEET | Ecology in Spain; appears to be for members | [aeet.org](https://www.aeet.org/es/) |
| OFER-TRABEC | Public research jobs and grants, Spain | [RedIRIS](https://listserv.rediris.es/cgi-bin/wa?A0=OFER-TRABEC) |
| JISCMail environment lists | UK, by topic | [JISCMail](https://jiscmail.ac.uk/mailinglists/category/C10.html) |

I found no active, open list for Latin American ecology. Openings there mostly appear as university admission calls
(*convocatorias*), which the university scan looks for.

## Letting the program read your lists

1. In your mail, make a folder (label) such as `Lists` and a filter that puts list email there.
2. Create an app password for your mail account.
3. Set these environment variables, then run `gradscout`:

```
GRADSCOUT_IMAP_HOST=imap.gmail.com
GRADSCOUT_IMAP_USER=you@example.com
GRADSCOUT_IMAP_PASSWORD=your-app-password
GRADSCOUT_IMAP_FOLDER=Lists
```

It opens that one folder read-only, looks at the last 120 days, and does not mark anything as read. Or export the
folder and set `GRADSCOUT_MBOX=/path/to/lists.mbox`.
