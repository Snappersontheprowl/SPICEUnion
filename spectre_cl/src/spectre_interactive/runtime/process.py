"""Start, drain and terminate a single Spectre child process."""

import subprocess


def launch(executable, netlist, output):
    # Spectre prefixes the input argument with "./" to name the SKILL log.
    # Use a local basename and keep the original include search directory.
    (output / netlist.name).symlink_to(netlist)
    command = [executable, netlist.name, "-I" + str(netlist.parent), "+interactive", "-64", "+mt=1",
               "-format", "psfascii", "-raw", str(output / "raw"),
               "+log", str(output / "spectre.out"), "+lqtimeout", "30"]
    return subprocess.Popen(
        command, cwd=output, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1,
    )


def stream_output(process, log, events):
    try:
        for line in process.stdout:
            log.write(line)
            log.flush()
            events.put(line)
    except (OSError, ValueError) as error:
        events.put(error)
    finally:
        events.put(None)


def shutdown(process, reader):
    if process.poll() is None:
        try:
            process.stdin.write("(sclQuit)\n")
            process.stdin.flush()
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait(timeout=5)
    if reader and reader.ident is not None:
        reader.join(timeout=2)
    for stream in (process.stdin, process.stdout):
        if stream:
            try:
                stream.close()
            except BrokenPipeError:
                # The child has been reaped. A final buffered flush can still
                # see EPIPE and must not prevent release of the process slot.
                pass
