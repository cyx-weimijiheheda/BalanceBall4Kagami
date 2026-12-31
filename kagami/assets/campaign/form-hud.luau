-- SPDX-License-Identifier: Apache-2.0
function tick(self)
    local hud = kagami.get(self, "ScriptState").values
    local player = kagami.get(kagami.find("roller"), "ScriptState").values
    local form = player[2]
    local degrees = math.floor(math.max(0, player[7]) + 0.5)
    local roller = if form == 0 then 1 else 0
    local cube = if form == 1 then 1 else 0
    local football = if form == 2 then 1 else 0
    if hud[1] ~= roller or hud[2] ~= cube or hud[3] ~= football or hud[8] ~= degrees then
        hud[1], hud[2], hud[3], hud[8] = roller, cube, football, degrees
        kagami.set(self, "ScriptState", {values = hud})
    end
end
