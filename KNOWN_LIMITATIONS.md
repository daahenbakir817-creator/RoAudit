# Known limitations

**Static analysis only.** RoAudit reads text. It never runs code, so it cannot know how often a branch runs, how large a tree is, how long an object lives or whether a pattern costs measurable time.

**Scripts only.** Meshes, terrain, attributes, physics settings and other content of a place are not reviewed. Scripts in packages from the Creator Store are treated like your own.

## Types and data flow

- Types are not inferred and annotations are ignored. Rules recognize services, not arbitrary objects.
- Values are followed through locals that are never reassigned, within one file. Return values, parameters and most table fields are not followed.
- Functions called by a callback are followed only within the file, when called unconditionally and when their name is unique there.
- Event wrappers, class frameworks and custom schedulers are mostly invisible, which causes missed findings.

## Imports and Rojo

- Only one project file is read. Nested projects, `$path` to a project file, glob rules, `.meta.json` and generated sourcemaps are ignored.
- Paths must stay inside the scan root. An automatically found project that breaks this is skipped with a message.
- Projects that build to another folder, such as roblox-ts, resolve few imports. Scan the output folder where possible.
- `require` with a computed path stays unresolved. The summary shows how many.

## Individual rules

Each entry in the [rule reference](docs/rules.md) lists its own limits. The most important ones:

- **RA501** treats any comparison, lookup or function call that receives the value as a check, even a useless one, and skips handlers that mention a permission. It misses many unsafe handlers.
- **RA307** recognizes stores created in the same file, not wrappers such as ProfileStore.
- **RA302 and RA403** describe structure. A long dispatcher or a deliberate copy can be fine.

## Parser

- One syntax error stops analysis of that file. The scan continues, reports the file and exits with code 2.
- `declare` definition files and very deep nesting (roughly 300 levels, or 100 nested callbacks) are rejected.
- Files over 2 MiB, links and junctions are skipped or rejected.
- Luau evolves. New syntax needs a parser update.

## Place files and Studio

- Scripts that were compiled, as in some published plugins, contain no source and are reported as unreadable.
- Linked sources and scripts created while the game runs are not seen.
- Two scripts with the same name in the same place cannot be told apart, so their relative imports stay unresolved.
- The plugin shows checks across several scripts only in its panel, not in the script editor.

## Windows

The portable package contains no program signed by RoAudit. Windows application control blocks unsigned programs, so there is no installer or `.exe` until the project can sign them.

## Comparisons

- A renamed file or edited line appears as resolved plus new.
- Results that depend on several files become *unverified* when files are missing, unreadable or mapped differently.
- The JSON schema and fingerprints may change before 1.0.
