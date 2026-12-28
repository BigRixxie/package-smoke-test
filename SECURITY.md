# Security

Please report vulnerabilities privately with *Security → Report a vulnerability* on
GitHub, not in a public issue. Only the latest release gets fixes.

## What is protected

The program runs software it does not trust. It assumes that the configuration is
written by the maintainer, and that the package, its metadata and its output can be
hostile.

- **Your computer.** Linux packages run only in a new container without mounted
  directories. Windows and macOS packages are installed on the machine itself, so the
  program refuses unless it is a runner hosted by GitHub or you pass
  `--allow-host-install`.
- **Files.** Archives are checked before unpacking: absolute paths, `..`, links that
  leave the directory, devices and oversized content are rejected. Only directories
  which the program made are deleted.
- **Commands.** No text of a package or a workflow reaches a shell.
- **Reports.** Output is escaped, so a package cannot add links or HTML to the summary
  or give commands to GitHub Actions.
- **Downloads.** Only assets of GitHub releases, only over HTTPS.
- **Time and memory.** Steps have time limits, output is limited, and all processes of
  a step are ended.

## What is not protected

- **On Windows and macOS runners the package can do anything the job can.** Variables of
  the job are not passed to it, but it runs as the same user, often as administrator,
  and can read files and processes of the runner. Test packages in a job of its own
  with `permissions: contents: read`, without secrets, and never publish from that job.
- A container is not a virtual machine. Do not analyse malware with this program.
- Containers have network access.
- A checksum from the same release shows that a file is complete, not who made it.
