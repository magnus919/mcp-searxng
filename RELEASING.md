# Releasing mcp-searxng

## Pre-release checklist

- [ ] All CI checks pass on `main`
- [ ] CHANGELOG.md has the release date filled in (replace `UNRELEASED`)
- [ ] Version in `pyproject.toml` matches the tag you are about to push
- [ ] README quick-start instructions tested end-to-end

## Cutting a release

1. **Update CHANGELOG.md** with the release date:

   ```bash
   # Replace UNRELEASED with today's date
   sed -i "s/UNRELEASED/$(date +%Y-%m-%d)/" CHANGELOG.md
   git add CHANGELOG.md
   git commit -m "release: v0.1.0"
   ```

2. **Tag and push:**

   ```bash
   git tag v0.1.0
   git push origin main
   git push origin v0.1.0
   ```

3. **Wait for the release workflow** to complete:

   - Go to the [Actions tab](https://github.com/magnus919/mcp-searxng/actions) and watch the `release` workflow
   - It builds linux/amd64 + linux/arm64, publishes to GHCR, and runs smoke tests
   - All three jobs (build, manifest, smoke-test) must pass

4. **Flip GHCR package visibility to public:**

   - Go to https://github.com/magnus919/mcp-searxng/pkgs/container/mcp-searxng
   - Click "Package settings" (right sidebar)
   - Under "Danger Zone", click "Change visibility" and select "Public"
   - Confirm

5. **Verify anonymous pull works:**

   ```bash
   docker pull ghcr.io/magnus919/mcp-searxng:0.1.0
   docker pull ghcr.io/magnus919/mcp-searxng:latest
   ```

6. **Create a GitHub Release** (optional but recommended):

   - Go to https://github.com/magnus919/mcp-searxng/releases/new
   - Select the `v0.1.0` tag
   - Title: `v0.1.0`
   - Copy the CHANGELOG entry into the release notes
   - Publish

## Post-release

- [ ] Verify `docker pull ghcr.io/magnus919/mcp-searxng:0.1.0` works from an unauthenticated context
- [ ] Verify `docker pull ghcr.io/magnus919/mcp-searxng:latest` resolves to the same image
- [ ] Test the quick-start flow from the README on a clean machine
