# Windows Path Handling Quirks

When working with Windows paths in Hermes, the following patterns are critical to avoid errors:

## Critical Path Issues

1. **Native Windows tools expect `C:\Users\user\...`** paths (backslash format)
2. **POSIX shell commands expect `/c/Users/user/...`** (forward slash format)
3. **Scratch files should use `$LOCALAPPDATA/Temp`** (not bare `/tmp`)


## Key Errors to Avoid

- Using `C:/Users/...` format with native Windows tools → "cannot change to" errors
- Using `$HOME` or `~` in paths that get passed to native tools → "not found" errors
- Mixing forward and backslashes in paths → "not found" or "cannot change to" errors

## Best Practices

1. **Always use `terminal` tool for shell commands** — it handles Windows path translation
2. **Use `$LOCALAPPDATA/Temp` for scratch files** instead of `/tmp`
3. **When calling native Windows programs, use `C:/Users/...` format** (forward slashes)
4. **Never hardcode `~/.hermes` paths** — always use `get_hermes_home()` or `$HERMES_HOME`

## Windows-Specific Tool Usage

```python
# Good: Using terminal for shell commands
result = terminal("ls /c/Users/user/Desktop/analytics")

# Good: Using forward slashes for native tools
result = terminal("node C:/Users/user/Desktop/analytics/lib/persist-server.ts")

# Good: Using scratch dir for temp files
with open(f"{TMPDIR}/temp_file.ts", "w") as f:
    f.write(content)
```

## Common Mistake Patterns

### ❝ WRONG
```python
# This fails with "cannot change to" or "not found"
result = terminal("node C:\Users\user\Desktop\analytics\lib\persist-server.ts")

# This also fails
result = terminal("ls ~/Desktop/analytics")
```

### ✔ CORRECT
```python
# This works correctly
result = terminal("ls /c/Users/user/Desktop/analytics")

# This works correctly for native tools
result = terminal("node C:/Users/user/Desktop/analytics/lib/ppersist-server.ts")

# This works correctly for scratch files
with open(f"{TMPDIR}/temp_file.ts", "w") as f:
    f.write(content)
```

## Key Takeaway

The **terminal** tool is your gateway to handling Windows paths correctly. When you need to run a native Windows command, always use `terminal` with the appropriate path format. Never hardcode paths that don't match the tool's expectations.


This is critical for avoiding path-related errors in Hermes operations on Windows systems.