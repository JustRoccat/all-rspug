-- author: coldbrxthe
-- version: 1.0.0
-- name: old-ui
-- requires: none

local plugin = {}

local function read_file(path)
  local handle = io.open(path, "r")
  if not handle then
    return nil
  end
  local text = handle:read("*a")
  handle:close()
  return text
end

local function config_dir()
  local xdg = os.getenv("XDG_CONFIG_HOME")
  if xdg and xdg ~= "" then
    return xdg .. "/rs-pug"
  end
  return (os.getenv("HOME") or "") .. "/.config/rs-pug"
end

local function source_label()
  local raw = read_file(config_dir() .. "/config.toml") or ""
  local source = raw:match('%[search%][^%[]-source%s*=%s*"([^"]*)"')
  if not source or source == "" then
    return "music"
  end
  local builtins = {
    youtube = "YouTube",
    soundcloud = "SoundCloud",
    sonum = "Sonum",
    unified = "Unified",
  }
  local lower = source:lower()
  if builtins[lower] then
    return builtins[lower]
  end
  for block in raw:gmatch("%[%[search%.custom_sources%]%]([^%[]*)") do
    local name = block:match('name%s*=%s*"([^"]*)"')
    if name and name:lower() == lower then
      return name
    end
  end
  return source
end

local SOURCE_LABEL = source_label()

function plugin.on_ui_config(_state)
  return {
    layout = {
      queue_width_percent = 40,
      visualizer_height = 5,
      show_progress_bar = true,
      show_volume_bar = true,
      show_statusbar = true,
      show_keybind_hints = true,
      show_search_bar = false,
      show_tabs = true,
      show_now_playing = true,
      show_borders = true,
      tab_bar_position = "top",
      tabs_width = 22,
      queue_position = "right",
      tabs_title = "   R S - P U G   ",
      now_playing_title = "   NOW PLAYING ",
      progress_title = " PROGRESS ",
      statusbar_title = " STATUS ",
      visualizer_style = "bars",
      custom_sections = {
        {
          id = "old_search",
          position = "top",
          height = 3,
          title = " SEARCH - press / to start ",
          border = "dim",
        },
      },
    },
  }
end

function plugin.on_ui_sections(state)
  local active_tab = state.active_tab or "discover"
  local query = state.search_query or ""
  if active_tab == "albums" and state.album_search_query then
    query = state.album_search_query
  end
  local item
  if state.search_mode or query ~= "" then
    local cursor = ""
    if state.search_mode then
      cursor = "█"
    end
    item = { type = "styled", text = "  " .. query .. cursor, fg = "info", bold = true }
  else
    local prompt
    if active_tab == "lyrics" then
      prompt = "lyrics for current track..."
    elseif active_tab == "local" then
      prompt = "search local files..."
    else
      prompt = "search " .. SOURCE_LABEL .. "..."
    end
    item = { type = "styled", text = prompt, fg = "dim" }
  end
  return { old_search = { item } }
end

return plugin
