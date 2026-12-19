# 等价性约定

目标为固定提交的 robot.api.parsing。suite、resource、init 的入口各有独立上下文。保留路径、文本、流、编码处理、data_only、tokenize_variables、lang、curdir 的签名顺序和语义。

- 分词比较逻辑语句的边界、空项、全部 token 类型、值、行、起止列与错误。列按 Unicode 码点计算。原始 tokenizer 与 FileReader 规范化后的文本分别测。
- 对外迭代器保留 EOS、虚拟 END、变量拆分和语义错误。对比异常所属模块、类名与消息。
- 模型比较节点实际类型、字段顺序、属性、tokens、errors、source、languages、分支及位置。完整模型额外核对序列化写回（仅内存），data_only 无保真写回承诺。
- 涵盖空白、管道、注释、续行、嵌套、模板、Unicode、变量、无效语法、空文件和大文件。对公开样本保留逐项差异。两边同样抛错单列统计。
- 上游 utest/parsing 覆盖 tokenizer、tokens、lexer、model、statements、错误位置和 suite 目录。应分别跑原版和注入被测实现的隔离进程，禁止修改只读对照或把仅跑原版当成验证。
- 不对执行器、Python 对象二进制 ABI 或整个生态作推断。通过范围以实际测试记录为准。
