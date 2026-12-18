# 数据库与 SQL

需要关系型数据库时，本地应用默认选 SQLite，服务端默认选 PostgreSQL。已有项目沿用现有数据库。

## SQL 与表结构

- 表名、字段名和查询别名一律使用小写字母，单词间用下划线分隔（`snake_case`）。映射到 Java 属性的列别名也遵循此规则。
- 每张表、每个字段和索引等对象都必须有非空注释，说明用途或业务含义。建表和变更表结构时同步添加、保留或更新注释。
- 支持对象注释的数据库必须使用原生 `COMMENT` 语法。SQLite 等缺少对象注释语法的数据库，在 DDL 中紧邻每个对象的声明写 `--` 或 `/* … */` 注释。
- 注释语言按项目约定选择。项目未明确规定时，参考已有表和字段的注释，保持语言一致。
- 禁止使用触发器和外键约束，包括由 ORM 自动生成的外键。关联校验、级联更新与删除等逻辑由应用层负责，禁止借助其他数据库机制实现这些业务逻辑。
- 项目已有迁移机制时，沿用其命名、目录和执行流程。保留已应用或已发布的迁移，修正通过新增迁移完成。

## Java 与 MyBatis-Plus

- Java 项目选择 ORM 时优先使用 MyBatis-Plus。允许直接调用内置 CRUD 和类型安全的 `LambdaQueryWrapper`、`LambdaUpdateWrapper`。
- 所有手写 SQL 语句和片段一律放在对应的 Mapper XML 中，包括动态条件、排序片段和子查询。禁止在 Java 中拼接或传入 SQL 字符串，包括通过 Wrapper 的 `apply`、`last`、`inSql`、`setSql` 等方法传入。
- Mapper 接口放在所属模块的 `mapper` 包，使用 `@Mapper`，自定义方法参数使用 `@Param`。禁止用注解内联或提供 SQL，包括 `@Select`、`@Insert`、`@Update`、`@Delete`、对应的 `*Provider` 注解和 `@SelectKey`。
- XML 与接口同模块、同名，直接放在 `src/main/resources/mapper/<接口名>.xml`，文件名须匹配 `classpath*:/mapper/*Mapper.xml`。以接口全限定名为 `namespace`，语句 `id` 与方法名一致，参数引用与 `@Param` 一致。
