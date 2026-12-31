-- SPDX-License-Identifier: Apache-2.0
function tick(self)
    local values = kagami.get(self, "ScriptState").values
    if values[1] == 5 then
        return
    end
    local player = kagami.get(kagami.find("roller"), "Transform").position
    local mask = values[2]
    for i = 1, 5 do
        local flag = bit32.lshift(1, i - 1)
        if bit32.band(mask, flag) == 0 then
            local relic = kagami.find("salt relic " .. i)
            local point = kagami.get(relic, "Transform").position
            local dx, dy, dz = player[1] - point[1], player[2] - point[2], player[3] - point[3]
            if dx ^ 2 + dy ^ 2 + dz ^ 2 < .95 ^ 2 then
                values[1] += 1
                values[2] = bit32.bor(values[2], flag)
                kagami.set(relic, "Transform", {position = {0, -100, 0}})
            end
        end
    end
    if values[2] ~= mask then
        kagami.set(self, "ScriptState", {values = values})
    end
end
