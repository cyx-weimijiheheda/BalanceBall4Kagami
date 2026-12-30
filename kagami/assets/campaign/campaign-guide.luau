-- SPDX-License-Identifier: Apache-2.0
function tick(self)
    local guide = kagami.get(self, "ScriptState").values
    local player = kagami.get(kagami.find("roller"), "ScriptState").values
    local nextAvailable = if guide[1] < 3 then player[6] else 0
    if guide[6] ~= nextAvailable then
        guide[6] = nextAvailable
        kagami.set(self, "ScriptState", {values = guide})
    end
end
