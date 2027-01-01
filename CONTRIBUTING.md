# Contributing

The project is in the **design review** phase. Corrections to the documents are the most useful contribution now. Code is accepted after the pages for v0.1 are approved ([review status](docs/review-status.md)).

## Correct a document

1. Open an issue that names the page, the statement, and the reason or source.
2. Change the page in a branch. If a value changes, change the [specification](docs/specs/README.md) first, and then every page that repeats it.
3. Update the [review status](docs/review-status.md), and the [decision log](docs/decisions/README.md) if a decision changes.

## Add code, after the approval

1. Take one work item from the [roadmap](docs/roadmap.md#work-breakdown), and name the branch after it, for example `m0.3-codebook`.
2. Follow the folder rules in [src](src/README.md).
3. Add tests with expected values from the specification.
4. Change the status of the item in the same pull request. The roadmap defines when an item is [ready and done](docs/roadmap.md#how-the-status-is-kept).

## Writing

- Mark each number as calculated, measured, or assumed, and give its source.
- Name the 3GPP specification, clause, and release.
- Do not present planned work as a result.

Contributions are published under the [MIT License](LICENSE).
