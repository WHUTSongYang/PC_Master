-- 智能电脑助手 价格数据库初始化脚本
-- 运行方式：mysql -u root -p < backend/db_init.sql

CREATE DATABASE IF NOT EXISTS pc_master
    DEFAULT CHARACTER SET utf8mb4
    DEFAULT COLLATE utf8mb4_unicode_ci;

USE pc_master;

CREATE TABLE IF NOT EXISTS hardware_products (
    id          INT            AUTO_INCREMENT PRIMARY KEY,
    category    VARCHAR(50)    NOT NULL          COMMENT '硬件类别，如 CPU / GPU / Motherboard',
    name        VARCHAR(500)   NOT NULL          COMMENT '商品名称',
    price       DECIMAL(10,2)  NOT NULL          COMMENT '参考价（人民币）',
    source_url  VARCHAR(1000)  DEFAULT ''        COMMENT '数据来源页面 URL',
    fetched_at  DATETIME       NOT NULL          COMMENT '抓取时间（UTC）',
    INDEX idx_category (category)
) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_unicode_ci
  COMMENT='中关村在线硬件价格数据，由爬虫写入，Agent 只读';
