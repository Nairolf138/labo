;; Generate an alert when either reading exceeds the other plus the margin.
;; Compute both bounds at 64 bits, including for readings near UINT32_MAX.
(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (local $a i64) (local $b i64)
  (local.set $a (i64.extend_i32_u (local.get $x)))
  (local.set $b (i64.extend_i32_u (local.get $y)))
  (i32.or
    (i64.gt_u (local.get $a) (i64.add (local.get $b) (i64.const 65537)))
    (i64.gt_u (local.get $b) (i64.add (local.get $a) (i64.const 65537))))))
