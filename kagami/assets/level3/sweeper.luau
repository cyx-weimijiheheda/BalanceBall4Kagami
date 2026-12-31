-- SPDX-License-Identifier: Apache-2.0
function tick(self)
    local state = kagami.get(self, "ScriptState").values
    local angle = kagami.tick() * kagami.dt * 1.3 + state[4]
    if state[5] == 1 then
        local swing = math.sin(angle) * .67
        kagami.set(self, "Transform", {
            position = {state[1] + 2.5 * math.sin(swing), state[2] - 2.5 * math.cos(swing), state[3]},
        })
    elseif state[5] == 2 then
        local rise = math.max(0, math.sin(angle * 2))
        kagami.set(self, "Transform", {position = {state[1], state[2] + 1.05 * rise, state[3]}})
    else
        local x = state[1] + 1.7 * math.sin(angle)
        kagami.set(self, "Transform", {position = {x, state[2], state[3]}})
    end
end
