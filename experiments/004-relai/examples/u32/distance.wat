(module (func (export "apply") (param $x i32) (param $y i32) (result i32)
  (select (i32.sub (local.get $x) (local.get $y))
          (i32.sub (local.get $y) (local.get $x))
          (i32.gt_u (local.get $x) (local.get $y)))))
