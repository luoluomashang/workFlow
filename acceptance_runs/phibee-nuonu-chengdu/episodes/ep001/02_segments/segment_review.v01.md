# ep001 分段审核（修订输出契约）

## duration

五段的 `target_duration_seconds` 均为 15.0；总时长为 75 秒。

## continuity

段落顺序为 1–5 且无缺口。每个后续段落的 `entry_state` 已逐字复用其上一段的 `exit_state`：s01→s02 为游客步道追逐，s02→s03 为竹叶遮挡，s03→s04 为木柱遮挡，s04→s05 为持帽、竹签和空盘状态。

## approved_asset_ids

所有 ID 均来自锁定视觉目录：角色/尺度为 `phibee-character`、`nuonu-character`、`duo-composite-style`；地点依序为 `panda-base-location`、`panda-base-location`、`kuanzhai-location`、`chuanchuan-location`、`chuanchuan-location`；道具均为 `phibee-hat`。地点 ID 与各自适用段落一致。

## dialogue

`dialogue_intent` 与 `audio_intent` 仅允许菲比啾比发出“菲比啾比”、糯糯发出“糯糯”；无旁白、无其他对白。

## audio

每段 `audio_intent.generated_background_music` 明确为 `false`，`audio_intent.subtitles` 明确为 `false`；只保留对应场景的环境音与动作音效。

## location_specificity

s01–s02 是成都大熊猫基地游客竹林步道，保持游客区域并不惊扰熊猫；s03 为宽窄巷子川西院落；s04–s05 为奎星楼街市井串串香店。全程规避可读招牌、菜单、Logo 与水印。
