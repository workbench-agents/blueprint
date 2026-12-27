# How the launcher and the session-start note read a repository's pin from .workbench.toml; sourced by them, never run.

# The start of the awk programs below. It leaves of each line what is code: without comments, the inside of multi-line
# strings, and the lines within an array, where what looks like a header is not one.
SKIP='
    function code(line,   out, c, q, t) {  # sets bare too: the code without its strings, to count brackets in
      out = bare = ""
      while (line != "") {
        if (long != "") {
          t = line
          if (long == "\"\"\"") gsub(/\\./, "  ", t)
          if (!(q = index(t, long))) break
          for (q += 3; q < index(t, long) + 5 && substr(t, q, 1) == substr(long, 1, 1); q++) {}  # it may end in one or two
          line = substr(line, q); long = ""
          continue
        }
        if (!match(line, /["\047#]/)) { out = out line; bare = bare line; break }
        out = out substr(line, 1, RSTART - 1); bare = bare substr(line, 1, RSTART - 1); line = substr(line, RSTART)
        c = substr(line, 1, 1)
        if (c == "#") break
        q = substr(line, 1, 3)
        if (q == "\"\"\"" || q == "\047\047\047") { long = q; line = substr(line, 4); out = out q; continue }
        if (c == "\"") match(line, /^"([^"\\]|\\.)*"/)
        else match(line, /^\047[^\047]*\047/)
        if (RSTART == 0) break
        out = out substr(line, 1, RLENGTH); line = substr(line, RLENGTH + 1)
      }
      return out
    }
    {
      inner = (long != "" || depth > 0)
      $0 = code($0)
      if (inner || $0 !~ /^[ \t]*\[/) { depth += gsub(/\[/, "", bare) - gsub(/\]/, "", bare); if (depth < 0) depth = 0 }
      if (inner) next
    }'

# pin_of: the version key of the [blueprint] table in the text on standard input, or nothing. [ \t] rather than a
# character class, for old awks.
pin_of() {
  awk "$SKIP"'
    /^[ \t]*\[/ { inside = ($0 ~ /^[ \t]*\[[ \t]*["\047]?blueprint["\047]?[ \t]*\][ \t]*$/); next }
    inside && /^[ \t]*version[ \t]*=/ {
      if (match($0, /["\047][0-9]+\.[0-9]+\.[0-9]+["\047]/)) { print substr($0, RSTART + 1, RLENGTH - 2); exit }
    }'
}

# has_section: whether the text on standard input has the table [blueprint], or one beneath it.
has_section() {
  awk "$SKIP"'
    /^[ \t]*\[[ \t]*["\047]?blueprint["\047]?[ \t]*[].]/ { found = 1; exit }
    END { exit !found }'
}
