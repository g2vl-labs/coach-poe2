-- Headless host for the user's installed Path of Building 2.
-- Stubs the SimpleGraphic API so PoB2's own calc modules run without a window,
-- never runs the updater, and never writes settings back into the install.

local callbackTable = { }
local mainObject
function runCallback(name, ...)
	if callbackTable[name] then return callbackTable[name](...)
	elseif mainObject and mainObject[name] then return mainObject[name](mainObject, ...) end
end
function SetCallback(name, func) callbackTable[name] = func end
function GetCallback(name) return callbackTable[name] end
function SetMainObject(obj) mainObject = obj end

local imageHandleClass = { }
imageHandleClass.__index = imageHandleClass
function NewImageHandle() return setmetatable({ }, imageHandleClass) end
function imageHandleClass:Load() self.valid = true end
function imageHandleClass:Unload() self.valid = false end
function imageHandleClass:IsValid() return self.valid end
function imageHandleClass:SetLoadingPriority() end
function imageHandleClass:ImageSize() return 1, 1 end

function RenderInit() end
function GetScreenSize() return 1920, 1080 end
function GetScreenScale() return 1 end
function GetDPIScaleOverridePercent() return 0 end
function SetDPIScaleOverridePercent() end
function SetClearColor() end
function SetDrawLayer() end
function SetViewport() end
function SetDrawColor() end
function DrawImage() end
function DrawImageQuad() end
function DrawString() end
function DrawStringWidth() return 1 end
function DrawStringCursorIndex() return 0 end
function StripEscapes(text) return text:gsub("%^%d", ""):gsub("%^x%x%x%x%x%x%x", "") end
function GetAsyncCount() return 0 end
function NewFileSearch() end
function SetWindowTitle() end
function GetCursorPos() return 0, 0 end
function SetCursorPos() end
function ShowCursor() end
function IsKeyDown() return false end
function Copy() end
function Paste() return "" end
function Deflate() return "" end
function Inflate() return "" end
function GetTime() return math.floor(os.clock() * 1000) end
function GetScriptPath() return "" end
function GetRuntimePath() return "" end
-- A throwaway user path so PoB2 never reads or writes the real Settings.xml
function GetUserPath() return POA_USER_PATH or "" end
function MakeDir() end
function RemoveDir() end
function SetWorkDir() end
function GetWorkDir() return "" end
function LaunchSubScript() end
function AbortSubScript() end
function IsSubScriptRunning() return false end
function GetSubScript() end
function LoadModule(fileName, ...)
	fileName = fileName:gsub("\\", "/")
	if not fileName:match("%.lua") then fileName = fileName .. ".lua" end
	local func, err = loadfile(fileName)
	if func then return func(...) end
	error("LoadModule() error loading '" .. fileName .. "': " .. err)
end
function PCall(func, ...)
	local ret = { pcall(func, ...) }
	if ret[1] then table.remove(ret, 1) return nil, unpack(ret) end
	return ret[2]
end
function PLoadModule(fileName, ...)
	fileName = fileName:gsub("\\", "/")
	if not fileName:match("%.lua") then fileName = fileName .. ".lua" end
	local func, err = loadfile(fileName)
	if func then return PCall(func, ...) end
	error("PLoadModule() error loading '" .. fileName .. "': " .. err)
end
function ConPrintf() end
-- stdout is the JSON channel to the Python worker; keep it clean
print = function() end
function ConPrintTable() end
function ConExecute() end
function ConClear() end
function SpawnProcess() end
function OpenURL() end
function SetProfiling() end
function Restart() end
function Exit() end
function TakeScreenshot() end
function GetCloudProvider() return nil end

arg = arg or { }

-- Pure-Lua fallback for lua-utf8 when running headless on Linux/macOS without the C module.
-- PoB2 only calls lua-utf8 for number formatting (Common.lua) and edit-box cursor movement.
local _utf8_fallback = {
	reverse = string.reverse,
	gsub = string.gsub,
	find = string.find,
	sub = string.sub,
	match = string.match,
	len = function(s) return #s end,
	lower = string.lower,
	upper = string.upper,
	byte = string.byte,
	char = string.char,
	next = function(s, i, step)
		step = step or 1
		local pos = (i or 1) + step
		if pos < 1 or pos > #s + 1 then return nil end
		return pos
	end,
}

local l_require = require
function require(name)
	if name == "lcurl.safe" or name == "lcurl" then return nil end
	if name == "lua-utf8" then
		local ok, mod = pcall(l_require, name)
		if ok and mod then return mod end
		return _utf8_fallback
	end
	return l_require(name)
end

dofile("Launch.lua")
-- Skip the update check: never touch the install
launch.CheckForUpdate = function() end
mainObject.continuousIntegrationMode = false
runCallback("OnInit")
runCallback("OnFrame")
if mainObject.promptMsg then error("PoB2 failed to start: " .. tostring(mainObject.promptMsg)) end
POA_BOOTED = true

-- ---------------------------------------------------------------------------
-- Path of Assistant API (called from pob_engine/worker.py)
-- ---------------------------------------------------------------------------
local json = l_require("dkjson")

local STAT_KEYS = {
	"FullDPS", "CombinedDPS", "TotalDPS", "AverageDamage",
	"Life", "EnergyShield", "Mana", "Spirit", "Armour", "Evasion",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal",
	"TotalEHP",
}

local function pickStats(output)
	local stats = { }
	if not output then return stats end
	for _, key in ipairs(STAT_KEYS) do
		local v = output[key]
		if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then
			stats[key] = v
		end
	end
	return stats
end

local function currentBuild()
	return mainObject.main.modes["BUILD"]
end

function poa_load_build(xmlText)
	-- PoB2 keeps the previous build's tabs when it cannot read the new XML: drop them first, so a
	-- failed load is an error and never the last character's items and stats
	local previous = currentBuild()
	if previous then
		previous.itemsTab, previous.calcsTab = nil, nil
	end
	mainObject.main:SetMode("BUILD", false, "Path of Assistant", xmlText)
	runCallback("OnFrame")
	local build = currentBuild()
	if not build or not build.calcsTab or not build.calcsTab.mainOutput then
		return json.encode({ ok = false, error = "PoB2 could not calculate this build." })
	end
	return json.encode({ ok = true, stats = pickStats(build.calcsTab.mainOutput) })
end

-- True when the item may go in this slot of the active item set / weapon set (shared by compare and equip)
local function slotAccepts(build, item, slotName, slot)
	local itemsTab = build.itemsTab
	local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
	return itemsTab:IsItemValidForSlot(item, slotName) and not slot.inactive
		and (not slot.weaponSet or slot.weaponSet == weaponSet)
		and (slot.weaponSet or slot.shown()) and true or false
end

-- Stats the way poa_compare reports them (FullDPS when the build uses it)
local function buildStats(build)
	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local useFullDPS = (calcBase and (calcBase.FullDPS or 0) > 0) or false
	local stats = useFullDPS and calcFunc({ }, true) or calcBase
	return pickStats(stats), useFullDPS and "FullDPS" or "CombinedDPS"
end

-- Equip an item in one slot of the loaded build and return the new build XML.
-- argText is JSON: { item = "<item text>", slot = "<PoB2 slot name>" }.
-- Nothing is written to disk: SaveDB only composes the XML text. The build is then loaded again
-- from that XML, so the stats returned (and every later compare) come from exactly what was saved.
function poa_equip(argText)
	local args = json.decode(argText)
	if type(args) ~= "table" or type(args.item) ~= "string" or type(args.slot) ~= "string" then
		return json.encode({ ok = false, error = "Bad equip request." })
	end
	local build = currentBuild()
	if not build or not build.itemsTab then
		return json.encode({ ok = false, error = "No build loaded." })
	end
	local itemsTab = build.itemsTab
	local slotName = args.slot
	local slot = itemsTab.slots[slotName]
	if not slot or slot.nodeId then
		return json.encode({ ok = false, error = "PoB2 has no equipment slot named '" .. slotName .. "' in this build." })
	end
	local item = new("Item"):Item((args.item:gsub("\r\n", "\n")))
	if not item.base then
		return json.encode({ ok = false, error = "PoB2 could not read this item." })
	end
	if not slotAccepts(build, item, slotName, slot) then
		return json.encode({ ok = false, error = "PoB2 says this item cannot go in " .. slotName .. " in this build." })
	end

	local replaced = itemsTab.items[slot.selItemId]
	local replacedName = replaced and replaced.name or nil
	-- From here on the loaded build is changed: any failure must make the caller reload it
	itemsTab:AddItem(item, true)
	slot:SetSelItemId(item.id)
	itemsTab:PopulateSlots()
	build.buildFlag = true
	runCallback("OnFrame")
	if not build.calcsTab or not build.calcsTab.mainOutput then
		return json.encode({ ok = false, dirty = true, error = "PoB2 could not calculate the build with this item." })
	end
	if slot.selItemId ~= item.id then
		return json.encode({ ok = false, dirty = true, error = "PoB2 did not keep the item in " .. slotName .. "." })
	end
	local xmlText = build:SaveDB("Path of Assistant")
	if type(xmlText) ~= "string" or xmlText == "" then
		return json.encode({ ok = false, dirty = true, error = "PoB2 could not save the build." })
	end

	local reloaded = json.decode(poa_load_build(xmlText))
	if not reloaded or not reloaded.ok then
		return json.encode({ ok = false, dirty = true, error = "PoB2 could not load the build it just saved." })
	end
	local stats, dpsStat = buildStats(currentBuild())
	return json.encode({
		ok = true,
		item = item.name,
		slot = slotName,
		replaced = replacedName,
		dps_stat = dpsStat,
		stats = stats,
		xml = xmlText,
	})
end

function poa_compare(itemText)
	local build = currentBuild()
	if not build or not build.itemsTab then
		return json.encode({ ok = false, error = "No build loaded." })
	end
	local itemsTab = build.itemsTab
	local item = new("Item"):Item((itemText:gsub("\r\n", "\n")))
	if not item.base then
		return json.encode({ ok = false, error = "PoB2 could not read this item." })
	end

	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local useFullDPS = (calcBase and (calcBase.FullDPS or 0) > 0) or false
	local base = useFullDPS and calcFunc({ }, true) or calcBase

	local slots = { }
	for slotName, slot in pairs(itemsTab.slots) do
		if slotAccepts(build, item, slotName, slot) then
			local selItem = itemsTab.items[slot.selItemId]
			local output = calcFunc({ repSlotName = slotName, repItem = item }, useFullDPS)
			slots[#slots + 1] = {
				slot = slotName,
				equipped = selItem and selItem.name or nil,
				stats = pickStats(output),
			}
		end
	end
	table.sort(slots, function(a, b) return a.slot < b.slot end)
	-- Mod lines PoB2 could not parse (shown red in PoB2): lets callers reject a bad translation
	local unsupported = { }
	for _, list in ipairs({ item.runeModLines, item.enchantModLines, item.implicitModLines, item.explicitModLines }) do
		for _, modLine in ipairs(list or { }) do
			if modLine.extra then
				unsupported[#unsupported + 1] = modLine.line
			end
		end
	end
	return json.encode({
		ok = true,
		item = item.name,
		unsupported = unsupported,
		dps_stat = useFullDPS and "FullDPS" or "CombinedDPS",
		base = pickStats(base),
		slots = slots,
	})
end

-- ---------------------------------------------------------------------------
-- Skills: what PoB2 calculates for each skill of the build
-- ---------------------------------------------------------------------------
local SKILL_STAT_KEYS = {
	"CombinedDPS", "TotalDPS", "TotalDotDPS", "AverageDamage", "Speed", "CritChance", "CritMultiplier", "HitChance",
	"BleedDPS", "IgniteDPS", "PoisonDPS", "ManaCost", "LifeCost", "Cooldown", "Duration", "AreaOfEffectRadiusMetres",
	"ProjectileCount", "PierceCount", "ChainMax", "ForkCountMax",
}

-- Every skill of the loaded build with its gems and what PoB2 calculates when it is the main skill.
-- The main skill is put back afterwards, so later compares see the build as it was loaded.
function poa_skills()
	local build = currentBuild()
	if not build or not build.skillsTab then
		return json.encode({ ok = false, error = "No build loaded." })
	end
	local mainGroup = build.mainSocketGroup
	local skills = { }
	for index, group in ipairs(build.skillsTab.socketGroupList) do
		local entry = { index = index, main = index == mainGroup, enabled = group.enabled and true or false, source = group.source, gems = { } }
		for _, gem in ipairs(group.gemList) do
			local gemData = gem.gemData
			entry.gems[#entry.gems + 1] = {
				name = gemData and gemData.name or gem.nameSpec, level = gem.level, quality = gem.quality,
				enabled = gem.enabled and true or false, support = gemData and gemData.grantedEffect.support and true or false,
			}
		end
		if group.enabled then
			build.mainSocketGroup = index
			wipeGlobalCache()
			local ok, output = pcall(function() return (select(2, build.calcsTab.calcs.getMiscCalculator(build))) end)
			if ok and type(output) == "table" then
				entry.stats = { }
				for _, key in ipairs(SKILL_STAT_KEYS) do
					local v = output[key]
					if type(v) == "number" and v == v and v ~= 0 and math.abs(v) ~= math.huge then entry.stats[key] = v end
				end
			end
		end
		skills[#skills + 1] = entry
	end
	build.mainSocketGroup = mainGroup
	wipeGlobalCache()
	return json.encode({ ok = true, skills = skills })
end

-- ---------------------------------------------------------------------------
-- A build from the character PoB2 downloaded (the body of GGG's answer)
-- ---------------------------------------------------------------------------
-- The name of the skill a gem gives, or nil for a support: PoB2 keeps a gem's effect under gemData
local function activeSkillName(gem)
	local effect = gem.grantedEffect or (gem.gemData and gem.gemData.grantedEffect)
	if effect and not effect.support then return effect.name end
end

local function mainSkillName(build)
	local group = build.skillsTab.socketGroupList[build.mainSocketGroup]
	for _, gem in ipairs(group and group.gemList or { }) do
		local name = activeSkillName(gem)
		if name then return name end
	end
end

-- The best supported group holding the skill that was the main one, or else the one doing the most damage.
-- The weapon's basic attack, a group PoB2 adds on its own, is only for a character with nothing else.
local function chooseMainGroup(build, wanted)
	local best, bestScore
	for index, group in ipairs(build.skillsTab.socketGroupList) do
		for _, gem in ipairs(group.gemList) do
			if wanted and group.enabled and group.source ~= "Default Attack" and activeSkillName(gem) == wanted
				and (not bestScore or #group.gemList > bestScore) then
				best, bestScore = index, #group.gemList
			end
		end
	end
	if best then return best end
	local basic
	for index, group in ipairs(build.skillsTab.socketGroupList) do
		if group.enabled then
			build.mainSocketGroup = index
			wipeGlobalCache()
			local ok, output = pcall(function() return (select(2, build.calcsTab.calcs.getMiscCalculator(build))) end)
			local dps = ok and type(output) == "table" and output.CombinedDPS or 0
			if group.source == "Default Attack" then
				if dps > 0 then basic = basic or index end
			elseif not bestScore or dps > bestScore then
				best, bestScore = index, dps
			end
		end
	end
	return (not bestScore or bestScore <= 0) and basic or best or 1
end

-- Every name of the gems that came in, so the caller can tell which ones were left out
local function gemNames(build)
	local names = { }
	local function add(name)
		if name and name ~= "" then
			names[#names + 1] = name
		end
	end
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		for _, gem in ipairs(group.gemList) do
			add(gem.nameSpec)
			if gem.gemData then
				add(gem.gemData.name)
				add(gem.gemData.baseTypeName)
			end
		end
	end
	return names
end

-- argText is JSON: { response = "<GGG's answer>", previous = "<build XML, or empty>" }.
-- The same two functions PoB2's Import tab runs, on top of the previous build as when the player
-- imports again: that keeps its configuration and main skill. Nothing is written to disk.
-- The quest rewards come in with the passives, where PoB2 has them since 0.27: an older one, which
-- has them in its configuration, would leave them all out.
function poa_import(argText)
	local args = json.decode(argText)
	local response = type(args) == "table" and json.decode(args.response or "")
	local char = type(response) == "table" and response.character
	if type(char) ~= "table" or type(char.passives) ~= "table" or type(char.equipment) ~= "table"
		or type(char.skills) ~= "table" then
		return json.encode({ ok = false, error = "That is not a character." })
	end
	if data.questRewards then
		return json.encode({ ok = false, outdated = true, error = "PoB2 0.27 or newer is needed." })
	end
	local previous = currentBuild()
	if previous then
		previous.itemsTab, previous.calcsTab = nil, nil
	end
	local base = args.previous ~= "" and args.previous or nil
	mainObject.main:SetMode("BUILD", false, "Path of Assistant", base)
	runCallback("OnFrame")
	local build = currentBuild()
	if not build or not build.importTab or not build.calcsTab then
		return json.encode({ ok = false, error = "PoB2 could not start a build." })
	end
	local wanted = base and mainSkillName(build) or nil
	char.jewels = char.jewels or { }
	build.importTab:ImportPassiveTreeAndJewels(char)
	build.calcsTab:BuildOutput()
	build.importTab:ImportItemsAndSkills(char)
	build.mainSocketGroup = chooseMainGroup(build, wanted)
	wipeGlobalCache()
	build.buildFlag = true
	runCallback("OnFrame")
	local xmlText = build:SaveDB("Path of Assistant")
	if type(xmlText) ~= "string" or xmlText == "" then
		return json.encode({ ok = false, error = "PoB2 could not save the build." })
	end
	return json.encode({
		ok = true,
		xml = xmlText,
		names = gemNames(build),
		stats = pickStats(build.calcsTab.mainOutput),
	})
end
